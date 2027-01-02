# -*- coding: utf-8 -*-
"""
data/earnings*.json  ->  index.html + data/co/*.json (회사별 자료 조각 — lite_page.py, 외부 의존 없음)

일본·미국·홍콩 세 시장을 한 페이지에 합친다. 시장마다 수집 소스도 원본 언어도
다르지만, 화면에 올라가는 행의 모양은 하나로 맞춘다 — pack_* 가 그 일을 한다.

주간 캘린더는 클라이언트에서 그린다. 주(週)를 넘길 때마다 서버가 없으니,
전 기간 데이터를 JSON으로 심어두고 JS가 해당 주만 잘라 렌더한다.

세 시장이 다 있어야 돌아가는 건 아니다. data/ 에 있는 것만 싣고, 없는 시장은
"미수집"으로 적는다. 없는 걸 빈 화면으로 두면 '발표가 없는 것'처럼 보인다.
"""
import base64
import calendar
import hashlib
import itertools
import json
import math
import os
import re
import unicodedata
import urllib.request
from difflib import SequenceMatcher
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import companies
import companies_hk
import companies_kr
import companies_eu
import companies_us
import fixcells
import lite_page
import rtget
import segop
from descriptions import DESC_KO
from markets import (CAP_STEPS, HK_TYPICAL, HKT, HOLIDAYS, JP_TYPICAL, KST, ETF_TITLE,
                     MARKET_KO, MARKET_ORDER, MARKETS, SECTOR_KO, SEG_KO_CJK,
                     SEG_KO_EN, SEG_KO_FULL, TIMING_KO, US_AMC, US_BMO, US_EDT,
                     US_EST, US_SECTOR_KO, USD_KRW, holiday_ko, excluded, us_listed_only, JP_NOCAP_KEEP, JP_NOCAP_DROP, US_LISTED_KEEP, blocked, blocked_set, hk_too_small, too_small, MIN_KRW_BY_MKT, SMALL_KEEP, HK_WEAK_KEEP, HK_BEAUTY, HK_US_DUAL)
from translit import to_korean

HERE = Path(__file__).parent
OUT = HERE / "index.html"
VERSION = HERE / "version.txt"

# 시장별 주목종목 사전. 코드가 시장 사이에 겹치므로(일본 8035 / 홍콩 08035)
# 합칠 때는 "jp:8035" 처럼 시장을 앞에 붙여 키를 만든다.
DICTS = {"jp": companies, "us": companies_us, "hk": companies_hk, "kr": companies_kr, "eu": companies_eu}

# 결산종별 표기를 짧게. 원문은 第１/第２/第３/本.
KIND_MAP = {"第１": "1Q", "第２": "2Q", "第３": "3Q", "本": "본결산"}

# ── 로고 ────────────────────────────────────────────────────────────────
# 회원님이 정한 어닝 사무라이 얼굴. **그림 파일을 두지 않고 SVG 로 그린다** —
# 이 저장소의 산출물은 index.html 한 장뿐이라, 그림을 따로 두면 그 규칙이 깨지고
# 캐시가 어긋났을 때 아이콘만 빈칸으로 뜬다. 한 군데서 만들어 파비콘과 제목 옆에
# 같이 쓴다(전에는 같은 SVG 를 두 곳에 손으로 붙여 넣어 두 그림이 달라졌다).
#
#   투구(검정) · 쿠와가타 뿔 둘(금) · 가운데 금색 문장 안에 오르는 화살표
#   노란 얼굴 · 검은 선글라스 · 웃는 입 · 양옆 어깨판(검정+금테)
LOGO_BG = "#141C33"        # 남색 바탕
LOGO_GOLD = "#F5B21C"
LOGO_GOLD_D = "#D9930F"    # 금색 그늘
LOGO_BLACK = "#17181C"
LOGO_FACE = "#FFC62B"

LOGO_SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
<rect width="128" height="128" rx="26" fill="{LOGO_BG}"/>
<g fill="{LOGO_BLACK}" stroke="{LOGO_GOLD}" stroke-width="2.6">
<rect x="7" y="54" width="20" height="56" rx="6"/>
<rect x="101" y="54" width="20" height="56" rx="6"/>
</g>
<g fill="{LOGO_GOLD}">
<rect x="7" y="54" width="20" height="7" rx="3.5"/>
<rect x="101" y="54" width="20" height="7" rx="3.5"/>
<circle cx="17" cy="73" r="4.6"/>
<circle cx="111" cy="73" r="4.6"/>
</g>
<g fill="none" stroke="{LOGO_GOLD}" stroke-width="14" stroke-linecap="round">
<path d="M46 56C30 46 16 30 14 9"/>
<path d="M82 56c16-10 30-26 32-47"/>
</g>
<circle cx="64" cy="76" r="38" fill="{LOGO_FACE}"/>
<path d="M23 62C23 37 41 21 64 21s41 16 41 41z" fill="{LOGO_BLACK}"/>
<rect x="19" y="53" width="90" height="11" rx="5.5" fill="{LOGO_BLACK}"/>
<circle cx="64" cy="39" r="13.5" fill="{LOGO_GOLD}"/>
<circle cx="64" cy="39" r="10.5" fill="{LOGO_BLACK}"/>
<path d="M56.5 43.5l5-5 3.5 3.5 5.5-7" fill="none" stroke="{LOGO_GOLD}"
      stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M73 32.5l-6.5.8 3.6 4.2z" fill="{LOGO_GOLD}"/>
<rect x="27" y="75" width="74" height="7" rx="3.5" fill="{LOGO_BLACK}"/>
<rect x="27" y="75" width="33" height="19" rx="8" fill="{LOGO_BLACK}"/>
<rect x="68" y="75" width="33" height="19" rx="8" fill="{LOGO_BLACK}"/>
<path d="M52 103q12 9 24 0" fill="none" stroke="{LOGO_GOLD_D}" stroke-width="4"
      stroke-linecap="round"/>
</svg>"""


# ── 국기 ────────────────────────────────────────────────────────────────
# **윈도우는 국기 이모지를 못 그린다.** 🇺🇸 는 문자 두 개(U+1F1FA U+1F1F8)를
# 폰트가 합쳐서 국기로 보여주는 것인데, 윈도우 기본 폰트에는 그 합침이 없어서
# 그냥 `US` 라는 글자 두 개로 뜬다. 맥·아이폰에서는 국기로 보이니 만든 사람은
# 모르고 지나간다. 그래서 국기는 이모지가 아니라 **SVG 로 그려 넣는다.**
#
# 표에 만 줄이 넘게 들어가므로 SVG 를 줄마다 심으면 안 된다. 스타일시트에
# 한 번만 담고 화면에서는 `<span class="fl fl-us">` 로 부른다.
FLAG_SVG = {
    "jp": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 21 15">'
           '<rect width="21" height="15" fill="#fff"/>'
           '<circle cx="10.5" cy="7.5" r="4.4" fill="#BC002D"/></svg>'),
    "us": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 21 15">'
           '<rect width="21" height="15" fill="#fff"/><g fill="#B22234">'
           '<rect width="21" height="1.15"/><rect y="2.3" width="21" height="1.15"/>'
           '<rect y="4.6" width="21" height="1.15"/><rect y="6.9" width="21" height="1.15"/>'
           '<rect y="9.2" width="21" height="1.15"/><rect y="11.5" width="21" height="1.15"/>'
           '<rect y="13.8" width="21" height="1.2"/></g>'
           '<rect width="9" height="8.05" fill="#3C3B6E"/><g fill="#fff">'
           '<circle cx="2" cy="2" r=".75"/><circle cx="4.5" cy="2" r=".75"/>'
           '<circle cx="7" cy="2" r=".75"/><circle cx="3.25" cy="4" r=".75"/>'
           '<circle cx="5.75" cy="4" r=".75"/><circle cx="2" cy="6" r=".75"/>'
           '<circle cx="4.5" cy="6" r=".75"/><circle cx="7" cy="6" r=".75"/></g></svg>'),
    # 홍콩기의 자형화(紫荊花)는 다섯 잎이다. 잎마다 별이 하나씩 더 있지만
    # 16px 에서는 안 보이므로 잎만 그린다.
    "hk": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 21 15">'
           '<rect width="21" height="15" fill="#DE2910"/>'
           '<g fill="#fff" transform="translate(10.5,7.5)">'
           '<ellipse cx="0" cy="-3.3" rx="1.2" ry="2.2"/>'
           '<ellipse cx="0" cy="-3.3" rx="1.2" ry="2.2" transform="rotate(72)"/>'
           '<ellipse cx="0" cy="-3.3" rx="1.2" ry="2.2" transform="rotate(144)"/>'
           '<ellipse cx="0" cy="-3.3" rx="1.2" ry="2.2" transform="rotate(216)"/>'
           '<ellipse cx="0" cy="-3.3" rx="1.2" ry="2.2" transform="rotate(288)"/>'
           '</g></svg>'),
    # 태극기 — 16px 에서는 괘의 마디가 안 보이므로 태극과 네 괘의 자리만 그린다.
    "kr": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 21 15">'
           '<rect width="21" height="15" fill="#fff"/>'
           '<g transform="translate(10.5,7.5) rotate(33.7)">'
           '<path d="M-3.6,0a3.6,3.6 0 0 1 7.2,0z" fill="#CD2E3A"/>'
           '<path d="M-3.6,0a3.6,3.6 0 0 0 7.2,0z" fill="#0047A0"/>'
           '<circle cx="-1.8" cy="0" r="1.8" fill="#CD2E3A"/><circle cx="1.8" cy="0" r="1.8" fill="#0047A0"/></g>'
           '<g fill="#000"><rect x="2.2" y="1.6" width="3.2" height="2.2" transform="rotate(-56 3.8 2.7)"/>'
           '<rect x="15.6" y="11.2" width="3.2" height="2.2" transform="rotate(-56 17.2 12.3)"/>'
           '<rect x="15.6" y="1.6" width="3.2" height="2.2" transform="rotate(56 17.2 2.7)"/>'
           '<rect x="2.2" y="11.2" width="3.2" height="2.2" transform="rotate(56 3.8 12.3)"/></g></svg>'),
    # 유럽 — 파란 바탕에 노란 별 열둘(16px 에서는 점으로 충분하다)
    "eu": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 21 15">'
           '<rect width="21" height="15" fill="#003399"/><g fill="#FFCC00">'
           + "".join('<circle cx="%.2f" cy="%.2f" r="0.75"/>' % (10.5 + 4.6 * __import__("math").sin(i * 0.5236),
                                                                7.5 - 4.6 * __import__("math").cos(i * 0.5236)) for i in range(12))
           + '</g></svg>'),
}


def flag_css() -> str:
    """국기 한 벌을 스타일시트에 담는다."""
    return "\n".join(f'.fl-{m} {{ background-image:url("{data_uri(svg)}"); }}'
                     for m, svg in FLAG_SVG.items())


def flag_html(m: str) -> str:
    return f'<span class="fl fl-{m}" role="img" aria-label="{MARKETS[m]["ko"]}"></span>'


def data_uri(svg: str) -> str:
    """SVG 를 data: 주소로. `#` 과 따옴표만 바꾸면 브라우저가 그대로 읽는다."""
    one = " ".join(svg.split())
    return ("data:image/svg+xml,"
            + one.replace("#", "%23").replace('"', "'").replace("<", "%3C")
                 .replace(">", "%3E").replace("&", "%26"))


# 회원님이 그림 파일을 올려 두면 SVG 대신 그걸 쓴다. 저장소 맨 위에 `logo.png`
# (또는 .svg/.webp/.jpg) 라는 이름으로 두면 된다 — GitHub 웹에서 끌어다 놓으면 끝.
LOGO_TYPES = {".png": "image/png", ".svg": "image/svg+xml",
              ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def logo_uri() -> str:
    """올려 둔 그림이 있으면 그것, 없으면 SVG 로 그린 것.

    파비콘·제목 옆·홈화면 아이콘이 모두 이 한 곳에서 나온다(페이지에 적는 주소는 logo_href).
    """
    for ext, mime in LOGO_TYPES.items():
        p = HERE / ("logo" + ext)
        if not p.exists():
            continue
        raw = p.read_bytes()
        # 파비콘까지 이 그림 하나로 쓰므로 너무 크면 페이지가 무거워진다.
        # 그래도 **말없이 무시하지는 않는다** — 회원님이 올린 것이 안 쓰이면
        # 왜 안 바뀌었는지 알 길이 없다.
        if len(raw) > 600_000:
            print(f"  ! {p.name} 이 {len(raw)/1024:,.0f}KB 라 페이지가 무거워집니다. "
                  f"그래도 그대로 씁니다.")
        print(f"  로고: {p.name} ({len(raw)/1024:,.0f}KB)")
        return f"data:{mime};base64," + base64.b64encode(raw).decode()
    return data_uri(LOGO_SVG)


def logo_href() -> str:
    """페이지에 적는 로고 주소. 84KB 그림을 글로 두 번 심어 열 때마다 130KB 를 더 받았다(12/24) — 이제 옆에 있는
    logo.* 파일을 부른다. ?v= 는 그림이 바뀌면 달라져 옛 그림이 남지 않는다. 올린 그림이 없으면 예전처럼 SVG 를 심는다."""
    uri = logo_uri()
    for ext in LOGO_TYPES:
        p = HERE / ("logo" + ext)
        if p.exists():
            return f"logo{ext}?v={hashlib.md5(p.read_bytes()).hexdigest()[:8]}"
    return uri



def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def us_utc_offset(d: date) -> int:
    """미국 동부 표준시 오프셋. 3월 둘째 일요일 ~ 11월 첫째 일요일이 서머타임."""
    def nth_sunday(year, month, n):
        first = date(year, month, 1)
        first += timedelta(days=(6 - first.weekday()) % 7)     # 그 달 첫 일요일
        return first + timedelta(weeks=n - 1)
    start = nth_sunday(d.year, 3, 2)
    end = nth_sunday(d.year, 11, 1)
    return US_EDT if start <= d < end else US_EST


def to_kst(mkt: str, day: str, hhmm: str, timing: str):
    """현지 발표 시점을 한국 시각으로 옮긴다.

    돌려주는 값: (한국날짜, 'HH:MM', 정확도)
      정확도 1 = 원본에 실제 시각이 있었다 (홍콩)
      정확도 0 = 통상 시각으로 어림했다 (미국 장전/장후, 일본 15시)
    시각을 전혀 모르면 ('', 0) 으로 두고 날짜만 옮기지 않는다 —
    모르는 걸 아는 척하면 캘린더가 조용히 거짓말을 한다.
    """
    d = date.fromisoformat(day)
    if mkt == "kr":
        # 한국은 이미 KST 다. 시각이 있으면(어닝콜 일정의 예정 시각) 그대로 쓰되 정확도는 0(「경」) —
        # 공시로 확정된 시각이 아니다. 없으면(DART 접수일만 있는 지난 공시) 날짜만 두고 시각은 비운다. 지어내지 않는다.
        return day, (hhmm or ""), 0
    if mkt == "eu":
        # 유럽은 다음 발표 '날짜'만 받는다(stockanalysis). 시각은 모르므로 비운다 — 지어내지 않는다.
        return day, "", 0
    if mkt == "jp":
        # JST 와 KST 는 둘 다 UTC+9 라 시차가 없다. 날짜도 그대로다.
        # TDnet 공시에는 실제 시각이 찍혀 온다 — 그럴 때만 정확도 1 이다.
        # 닛케이 예정에는 시각이 없어 15시로 어림한다(정확도 0).
        if hhmm:
            return day, hhmm, 1
        return day, "%02d:%02d" % JP_TYPICAL, 0
    if mkt == "hk":
        if hhmm:
            h, m = int(hhmm[:2]), int(hhmm[3:5])
            exact = 1
        else:
            h, m = HK_TYPICAL
            exact = 0
        shift = KST - HKT                                       # 한국이 1시간 빠르다
    else:                                                       # 미국
        if hhmm:
            # SEC 8-K 접수 시각(동부). 실제로 낸 시각이라 정확도 1 이다.
            # 날짜는 접수일 기준으로 옮긴다(장후 8-K 가 이튿날 아침에 접수되기도 한다).
            day = hhmm[:10] if len(hhmm) > 5 else day
            d = date.fromisoformat(day)
            h, m = int(hhmm[-5:-3]), int(hhmm[-2:])
            shift = KST - us_utc_offset(d)
            total = h * 60 + m + shift * 60
            day_shift, mins = divmod(total, 24 * 60)
            return (d + timedelta(days=day_shift)).isoformat(), "%02d:%02d" % divmod(mins, 60), 1
        if timing == "장전":
            h, m = US_BMO
        elif timing == "장후":
            h, m = US_AMC
        else:
            return "", "", 0                                    # 시각을 모르면 옮기지 않는다
        exact = 0
        shift = KST - us_utc_offset(d)
    total = h * 60 + m + shift * 60
    day_shift, mins = divmod(total, 24 * 60)
    return (d + timedelta(days=day_shift)).isoformat(), "%02d:%02d" % divmod(mins, 60), exact


def load(mkt: str):
    """시장 하나치 수집 결과를 읽는다. 없으면 None — 있는 것만 싣는다."""
    path = HERE / "data" / MARKETS[mkt]["data"]
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  ! {path.name} 읽기 실패: {e}")
        return None
    raw.setdefault("rows", [])
    raw.setdefault("ok_days", sorted({r["date"] for r in raw["rows"]}))
    if mkt == "jp":
        merge_jp_past(raw)
        merge_jp_sched(raw)
    if mkt == "us":
        merge_us_fpi(raw)
    if mkt == "kr":
        # DART 공시 목록은 회사별로 받아 그 기간이 통째로 덮인다 — 첫 공시일부터 오늘까지가 '받은 날'이다.
        # 앞날(어닝콜 예정)은 잡힌 회사만 있으므로 받은 날로 치지 않는다(past_only — 오늘 뒤는 '아직 공시 전').
        days = sorted(r["date"] for r in raw["rows"] if r.get("date") and not r.get("upcoming"))
        today = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
        if days:
            d0 = date.fromisoformat(days[0])
            raw["ok_days"] = [(d0 + timedelta(days=i)).isoformat() for i in range((today - d0).days + 1)]
        else:
            raw["ok_days"] = []
    if mkt == "eu":
        # 회사마다 '다음 발표일' 하나씩 받는다 — 오늘부터 가장 먼 예정일까지가 받은 날이다(그 사이 빈 날은 정말 발표가 없는 날).
        ds = sorted(r["date"] for r in raw["rows"] if r.get("date"))
        today = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
        raw["ok_days"] = [(today + timedelta(days=i)).isoformat()
                          for i in range((date.fromisoformat(ds[-1]) - today).days + 1)] if ds else []
    return raw


def merge_us_fpi(raw: dict):
    """나스닥 캘린더에 없는 미국 상장 외국 회사의 실적 6-K(scrape_us_fpi.py).
    매그넘(MICC)·유니레버·리오틴토·디아지오처럼 나스닥이 안 싣는 회사들이다.
    같은 회사가 같은 날 이미 있으면 더하지 않는다."""
    path = HERE / "data" / "earnings_us_fpi.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("rows", [])
    except (ValueError, OSError):
        return
    have = {(r["code"], r["date"]) for r in raw["rows"]}
    add = [r for r in rows if (r["code"], r["date"]) not in have]
    raw["rows"] += add
    if add:
        print(f"  미국 상장 외국 회사(SEC 6-K) {len(add):,}건 더함")


# 일본만 소스가 둘이다. 닛케이는 **앞으로의 예정**을 주고 TDnet 은 **이미 나온
# 공시**를 준다. 닛케이는 발표를 마친 줄을 목록에서 지워버리므로(과거 날짜를 넣어
# 되받아도 0건이다) 닛케이만 보면 발표를 끝낸 회사가 다음 분기까지 사라진다 —
# 트레져팩토리(3093)가 7월에 1분기를 내고 10월까지 사이트에서 없었다.
#
# 합칠 때 두 가지를 지킨다.
#   * **같은 분기를 두 줄로 만들지 않는다.** TDnet 에 실제 공시가 있으면 그
#     회사·그 결산기·그 분기의 닛케이 '예정' 줄은 지운다. 회사가 예정일을 옮겼을
#     때 옛 예정과 실제 발표가 나란히 남는 것을 막는다. 남기는 쪽은 실제 쪽이다.
#   * **수집한 날을 합친다.** 닛케이가 못 받은 날이라도 TDnet 이 받았으면 그 날은
#     구멍이 아니다. 캘린더의 '미수집 구간' 표시가 그만큼 줄어든다.
def merge_jp_past(raw: dict):
    path = HERE / "data" / "earnings_jp_past.json"
    if not path.exists():
        return
    try:
        past = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  ! {path.name} 읽기 실패: {e}")
        return
    rows = past.get("rows", [])
    if not rows:
        return
    done = {(r["code"], r.get("fy", ""), r.get("kind", "")) for r in rows}
    # 같은 날 그 회사의 실제 공시가 있으면, 분기가 달라도 그날의 '예정' 줄은
    # 지운다. 아사히(2502)가 랜섬웨어로 결산이 밀려 8/14 에 1분기를 냈는데
    # 닛케이는 같은 날을 第２ 예정으로 갖고 있었다 — 분기가 달라 (code,fy,kind)
    # 판별을 통과해 같은 회사가 같은 날 두 줄로 섰다. 그날 정말 다른 분기가
    # 또 나오면 TDnet 이 실제 공시로 가져오므로 잃는 것이 없다.
    done_days = {(r["code"], r["date"]) for r in rows}
    kept = [r for r in raw["rows"]
            if (r["code"], r.get("fy", ""), r.get("kind", "")) not in done
            and (r["code"], r["date"]) not in done_days
            and not ETF_TITLE.search(r.get("title") or "")]        # ETF·ETN 의 결산단신은 회사가 아니다(10/31)
    dropped = len(raw["rows"]) - len(kept)
    # TDnet 목록에는 업종·거래소가 없고, **회사명은 줄임말이다** — 三菱ＵＦＪ,
    # アサヒ, ＯＢＣ. 그대로 두면 같은 회사가 지난주에는 「アサヒ」, 다음주에는
    # 「アサヒグループホールディングス」로 뜬다(3,284건 중 1,391건이 그랬다).
    # 같은 회사의 닛케이 줄에 있으면 그쪽 값을 옮겨 적는다. 지어내는 것이 아니라
    # 같은 회사의 같은 값이다. 닛케이에 없으면(646건) TDnet 줄임말을 그대로 둔다.
    # **가장 새 줄**의 이름을 쓴다 — 첫 줄을 쓰면 이름을 바꾼 회사가 옛 이름으로 남았다
    # (12/18 7606 ユナイテッドアローズ → ＴＡＢＡＹＡホールディングス 가 11월 발표에도 옛 이름).
    side = {}
    for r in raw["rows"]:
        if r["code"] not in side or (r.get("date") or "") >= (side[r["code"]].get("date") or ""):
            side[r["code"]] = r
    for r in rows:
        ref = side.get(r["code"])
        if not ref:
            continue
        if ref.get("name"):
            r["name"] = ref["name"]
        if not r.get("sector") and not r.get("market"):
            r["sector"] = ref.get("sector", "")
            r["market"] = ref.get("market", "")
    raw["rows"] = kept + rows
    raw["ok_days"] = sorted(set(raw["ok_days"]) | set(past.get("ok_days", [])))
    raw["source"] = (raw.get("source", "") + " + TDnet 결산단신(발표 완료분)").strip(" +")
    print(f"  일본 TDnet 발표 완료 {len(rows):,}건 / {len(past.get('ok_days', []))}일"
          f" · 닛케이 예정 {dropped:,}건을 실제 공시로 갈음")


# 일본의 셋째 소스 — JPX(일본거래소)의 결산발표 예정일 공식 엑셀.
# 닛케이가 데이터센터 IP 를 막아 CI 에서는 앞일이 자주 구멍이었다(8/17 이후가
# 통째로 「일본 미수집」으로 섰다). JPX 목록은 거래소에 신고된 전 종목 예정일이라
# 앞일을 공식으로 메운다(scrape_jp_sched.py, probe 8·9차).
#
# **이미 아는 줄을 이기지 못한다.** TDnet 은 실제 공시고 닛케이 예정은 (닿을 때는)
# 더 자주 갱신된다. 그래서 merge_jp_past 가 끝난 뒤에 불려, 아직 없는
# (code, fy, kind) 만 더한다 — 어휘를 닛케이 것에 맞춰 둔 이유다.
def merge_jp_sched(raw: dict):
    path = HERE / "data" / "earnings_jp_sched.json"
    if not path.exists():
        return
    try:
        sched = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  ! {path.name} 읽기 실패: {e}")
        return
    rows = sched.get("rows", [])
    if not rows:
        return
    have = {(r["code"], r.get("fy", ""), r.get("kind", "")) for r in raw["rows"]}
    # 같은 회사가 이미 그날 줄을 갖고 있으면(실제든 예정이든) 더하지 않는다 —
    # 두 예정 소스가 같은 날을 다른 분기로 적어 두 줄이 되는 것을 막는다.
    have_days = {(r["code"], r["date"]) for r in raw["rows"]}
    add = [r for r in rows
           if (r["code"], r.get("fy", ""), r.get("kind", "")) not in have
           and (r["code"], r["date"]) not in have_days]
    raw["rows"] += add
    raw["ok_days"] = sorted(set(raw["ok_days"]) | set(sched.get("ok_days", [])))
    raw["source"] = (raw.get("source", "") + " + JPX 발표 예정일").strip(" +")
    print(f"  일본 JPX 예정 {len(rows):,}건 중 {len(add):,}건을 더함"
          f" (나머지는 닛케이·TDnet 에 이미 있음)")


# ── 시장별 행 다듬기 ───────────────────────────────────────────────
# 어느 시장이든 결과는 같은 모양으로 나온다:
#   [날짜, 코드, 한글명, 결산기, 분기, 업종, 거래소, 원문, 변환등급, 시장, 발표시각, 시총]
# 뒤 세 칸(시장·발표시각·시총)이 이번에 늘어난 자리다. 시각과 시총은 미국만 있다.

# 일본·홍콩 시총. 원본 소스가 안 줘서 따로 받아둔 것(scrape_caps.py).
# 없으면 0 — 그 시장에는 규모 필터가 걸리지 않고, 화면이 그렇게 적는다.
def load_extra():
    """따로 받아둔 시총·업종. 원본 소스가 안 주는 것들이다."""
    p = HERE / "data" / "caps.json"
    if not p.exists():
        return {}, {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d.get("caps", {}), d.get("sectors", {})
    except (ValueError, OSError) as e:
        print(f"  ! caps.json 읽기 실패: {e}")
        return {}, {}


CAPS, SECTORS = load_extra()


def caps_hand_fallback():
    """data/caps_hand.json — 야후가 시총을 안 준 회사를 세션에서 주가×발행주식수로 구해 둔 것(십억 달러, 12/11).
    caps.json(수집기 담당)에 값이 생기면 그쪽이 이긴다. 시총 하한(500억 원)을 '모름'으로 빠져나가지 않게 하려는 것."""
    try:
        d = json.loads((HERE / "data" / "caps_hand.json").read_text(encoding="utf-8")).get("caps") or {}
    except (OSError, ValueError):
        return 0
    n = 0
    for k, v in d.items():
        if v and not CAPS.get(k):
            CAPS[k] = v
            n += 1
    return n


CAPS_HAND_N = caps_hand_fallback()


def kr_caps_fallback():
    """caps.json 에 한국 시총이 없으면 earnings_kr.json 의 cap_krw(받아 둔 값)를 caps.json 단위(십억 달러)로 옮겨 쓴다.
    환율은 caps.json 의 rates.KRW — 없으면 넣지 않는다(지어 넣지 않는다). scrape_caps.py 가 야후로 받으면 그쪽이 이긴다."""
    try:
        cos = json.loads((HERE / "data" / "earnings_kr.json").read_text(encoding="utf-8")).get("companies") or {}
        krw = float(json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("rates", {}).get("KRW") or 0)
    except (OSError, ValueError):
        return 0
    n = 0
    for code, c in cos.items():
        k = "kr:" + code
        if k not in CAPS and c.get("cap_krw") and krw > 0:
            CAPS[k] = round(c["cap_krw"] / krw / 1e9, 3)
            n += 1
    return n


KR_CAP_FALLBACK = kr_caps_fallback()


def eu_caps_fallback():
    """유럽 시총 — earnings_eu.json 의 cap(그 회사 통화, scrape_eu.py)을 caps.json 단위(십억 달러)로. 환율은 caps.json 의 rates.
    환율이 없는 통화는 넣지 않는다(지어 넣지 않는다)."""
    try:
        cos = json.loads((HERE / "data" / "earnings_eu.json").read_text(encoding="utf-8")).get("companies") or {}
        rates = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("rates", {})
    except (OSError, ValueError):
        return 0
    n = 0
    for code, c in cos.items():
        k = "eu:" + code
        r = 1.0 if c.get("cur") == "USD" else float(rates.get(c.get("cur") or "", 0) or 0)
        if k not in CAPS and c.get("cap") and r > 0:
            CAPS[k] = round(c["cap"] / r / 1e9, 3)
            n += 1
    return n


EU_CAP_FALLBACK = eu_caps_fallback()
try:
    INDUSTRIES = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("industries", {})
except (ValueError, OSError):
    INDUSTRIES = {}


OUT_KEYS = set()      # 뺀 종목(시장:코드) — 화면이 실시간 서버 이벤트로 이 회사들을 되살리지 않게 D.out 으로 싣는다


_HK_WEAK = {}
_HK_DESC = {}


def hk_weak(key, cap_usd_bn):
    """홍콩 '짜치는 회사'인가 — 회원님 12/3: "8년 동안 와리가리 움직이기만 하고 적자 너무 심하고 … 다 걸러 내라."
      적자 = 최근 3년(반기 여섯·분기 열둘) 중 절반 이상 영업적자 + 매출 연평균 성장 20% 미만 + 가장 최근 기간도 영업적자
      정체 = 실적이 6년 이상 있는데 매출 연평균 성장 3% 미만
    시총 1조 원 미만은 하나만 걸려도, 1조 원 이상은 둘 다 걸려야 뺀다. 실적이 두 해치가 안 되면 판단하지 않는다(안 뺀다).
    예외: markets.HK_WEAK_KEEP · 사업 설명이 미용(HK_BEAUTY)."""
    if key in _HK_WEAK:
        return _HK_WEAK[key]
    out = _hk_weak(key, HK_SHORT[key] if key in HK_SHORT and not HK_WEAK_LONG else FIN.get(key), cap_usd_bn)
    if key in HK_SHORT:                                  # 긴 이력으로 재면 달라지는 회사 — 기록에 남겨 회원님이 정하시게 한다
        other = _hk_weak(key, FIN.get(key) if not HK_WEAK_LONG else HK_SHORT[key], cap_usd_bn)
        if bool(other) != bool(out):
            HK_WEAK_DIFF[key] = other or "풀림"
    _HK_WEAK[key] = out
    return out


# 12/24 옛 반기를 1H17~1H18 까지 붙이자 위 규칙에 21곳이 새로 걸리고(퉁런탕 3613 · 탑스포츠 6110 · 넷드래곤 777 …) 4곳이 풀렸다. 이력을 채우는
# 일로 화면의 회사가 바뀌면 안 되므로, 이번에 새로 이은 회사는 잇기 전 점(HK_SHORT)으로 판단한다. 회원님이 긴 이력으로 재라고 하시면 True 로.
HK_WEAK_LONG = False
HK_SHORT = {}             # 시장:코드 -> 긴 이력을 잇기 전 기록(없던 회사는 None) — hk_long_fin 이 채운다
HK_WEAK_DIFF = {}         # 긴 이력으로 재면 판정이 달라지는 회사


def _hk_weak(key, rec, cap_usd_bn):
    """위 규칙으로 한 기록을 판단한다."""
    out = None
    if key not in HK_WEAK_KEEP and rec and rec.get("points"):
        if "ai" not in _HK_DESC:
            _HK_DESC["ai"] = _desc_ai()                  # 파일 여러 개를 읽는다 — 한 번만
        desc = (DESC_KO.get(key) or "") + " " + (_HK_DESC["ai"].get(key) or "") + " " + ((DESC.get(key) or {}).get("t") or "")
        f = pack_fin(rec) or {}
        per = {"H": 2, "Q": 4}.get(f.get("freq"), 1)
        pts = [p for p in f.get("points") or [] if len(p) > 1 and p[1]]
        if not HK_BEAUTY.search(desc) and len(pts) >= per * 2:
            yrs = (len(pts) - per) / per
            first, last = sum(p[1] for p in pts[:per]), sum(p[1] for p in pts[-per:])
            cagr = (last / first) ** (1 / yrs) - 1 if first > 0 and last > 0 and yrs > 0 else -1
            ops = [p[2] for p in pts[-per * 3:] if len(p) > 2 and p[2] is not None]
            last_op = pts[-1][2] if len(pts[-1]) > 2 else None
            loss = bool(ops) and sum(1 for o in ops if o < 0) / len(ops) >= 0.5 and cagr < 0.20 and last_op is not None and last_op < 0
            flat = yrs >= 6 and cagr < 0.03
            big = (cap_usd_bn or 0) * 1e9 * KRW_NOW >= 1e12
            if (loss and flat) or (not big and (loss or flat)):
                out = "정체·적자" if loss and flat else "적자" if loss else "정체"
    return out


# 광산(금·은·구리·우라늄·석탄·기타 금속 캐는 곳) — 회원님 12/11: "비즐라 실버 없애, 이런 광산 같은 회사 다 없애랬잖아."
# 고른 범위: 시총 100억 달러 미만만(뉴몬트·프리포트·서던코퍼·쯔진 같은 대형은 남긴다). 석유·가스는 이 규칙에 안 든다.
# 미국·홍콩은 caps.json 의 세부 업종(나스닥·야후), 일본은 업종 「鉱業」.
MINER_IND = re.compile(r"(?i)^(precious metals|metal mining|other industrial metals & mining|other precious metals & mining|"
                       r"other metals and minerals|gold|silver|copper|aluminum|uranium|coal mining|thermal coal|coking coal|"
                       r"mining & quarrying of nonmetallic minerals.*)$")
MINER_CAP_USD_BN = 10


# 세부 업종은 광산인데 캐는 회사가 아닌 곳 — 가스 유틸리티(MDU)·골재·시멘트(나이프리버·US라임·타이탄아메리카)·핵연료 농축(센트러스),
# 일본 「鉱業」 중 석유·가스(석유자원개발 1662 · K&O에너지 1663 — 석유·가스는 이 규칙 밖, 12/11 회원님 선택).
MINER_KEEP = {"us:MDU", "us:KNF", "us:USLM", "us:TTAM", "us:LEU", "jp:1662", "jp:1663", "jp:1605"}


def small_miner(m, sec, ind, cap, key=""):
    if not cap or cap >= MINER_CAP_USD_BN or key in MINER_KEEP:
        return False
    if m == "jp":
        return (sec or "") in ("鉱業", "광업")
    return bool(ind and MINER_IND.match(ind.strip()))


def drop_banks_reits(m, rows):
    """은행·리츠를 뺀다(회원님 지시, 세 시장 공통). 판별은 markets.excluded.

    **종목 단위로 뺀다.** 일본 TDnet 줄은 업종이 비어 오는 일이 많아서, 같은
    회사의 닛케이·JPX 줄 하나라도 `銀行業` 이면 그 회사의 모든 줄을 뺀다.
    """
    bad, small, weak, miner = set(), set(), set(), set()
    for r in rows:
        c = r.get("code")
        k = m + ":" + str(c)
        ind = INDUSTRIES.get(k, "")
        ind = "" if ind == "-" else ind
        sec = r.get("sector", "") or SECTORS.get(k, "")
        if excluded(m, r.get("name", ""), sec, ind, key=k) or blocked(m, c):
            bad.add(c)
        elif too_small(k, r.get("cap") or CAPS.get(k, 0), KRW_NOW):            # 시총 하한 — 홍콩 1,000억(12/3) · 미국·일본 500억(12/11) 원 미만
            bad.add(c)
            small.add(c)
        elif not (r.get("cap") or CAPS.get(k, 0)) and k not in SMALL_KEEP and (
                m in ("us", "jp", "hk")):
            # 시총 모름도 뺀다(회원님 12/11: "아무리 그래도 500억 언더는 그냥 가져오지마" — 시총 44억 도미타전기).
            # 미국: 나스닥 시총을 소수 첫째 자리(1억 달러)로 자르던 때 받은 줄은 0.05 미만이 0 으로 남았다 — 전부 소형(머서·레슬리스 등).
            # 일본·홍콩: 야후 시세가 없는 지방 거래소 단독·PRO Market·상장폐지·ETF·채권이다(실측 149곳 중 주가×주식수로 구한 곳 1곳).
            #   시총을 확인 못 하면 싣지 않는다. 큰 게 확실한 회사는 markets.SMALL_KEEP 에 넣는다(RIZAP 2928 — 삿포로).
            bad.add(c)
            small.add(c)
        elif small_miner(m, sec, ind, r.get("cap") or CAPS.get(k, 0), k):
            bad.add(c)
            miner.add(c)
        elif m == "hk" and hk_weak(k, r.get("cap") or CAPS.get(k, 0)):          # 홍콩 매출 정체·적자 지속(회원님 12/3)
            bad.add(c)
            weak.add(c)        # blocked = 회원님이 영원히 빼라고 한 회사(data/blocked.json)
            bad.add(c)
        # ETF·채권 펀드의 결산단신은 제목에 회계기준(日本基準·IFRS)이 없고 계산 기간(3月21日～9月20日)이 붙는다 — 실측 181건 전부 ETF(11/03)
        t = r.get("title") or ""
        if m == "jp" and re.search(r"[～〜~]", t) and not re.search(r"基準|IFRS|ＩＦＲＳ|四半期|中間", t):
            bad.add(c)
        # TDnet 줄의 제목이 ETF·ETN·上場投信 이면 회사가 아니다 — 닛케이 줄에는 이 거름이 있었는데(merge_jp_past) TDnet 줄에는 없어
        # 이름에 표가 없는 15종목이 샜다(12/1 회원님: JGB더블인버스 2251 · 순금신탁 1540 · NY다우 1679 … 실측 15건 전부 ETF·ETN)
        if m == "jp" and ETF_TITLE.search(t):
            bad.add(c)
    OUT_KEYS.update(m + ":" + str(c) for c in bad)
    if small:
        print(f"  {m}: 시총 {MIN_KRW_BY_MKT.get(m, 0) / 1e8:,.0f}억 원 미만 {len(small):,}종목 뺌")
    if miner:
        print(f"  {m}: 작은 광산 {len(miner):,}종목 뺌 — {' '.join(sorted(map(str, miner))[:20])}")
    if weak:
        print(f"  {m}: 매출 정체·적자 지속 {len(weak):,}종목 뺌 — {' '.join(sorted(weak)[:15])}")
    if m == "hk" and HK_WEAK_DIFF:
        print(f"  hk: 옛 이력까지 넣어 재면 판정이 바뀌는 회사 {len(HK_WEAK_DIFF)}곳(지금은 안 바꿈) — "
              f"{' '.join(k[3:] + '(' + v + ')' for k, v in sorted(HK_WEAK_DIFF.items()))}")
    return [r for r in rows if r.get("code") not in bad], len(bad)


def us_cal_q(fy):
    """'2026년 10월 분기' -> '3Q'. 나스닥은 분기가 **끝난 달**만 준다. 석 달 중 두 달이 든 달력 분기로 부른다(업계 관행 —
    엔비디아 8~10월 분기 = 달력 3Q, 코스트코 9~11월 = 4Q · 회원님 12/11). 끝난 달로 가르던 때는 10월 분기 135곳이
    4Q 로 찍혀 실적(3Q26)과 어긋났다. 한가운데 달 = 끝난 달 − 1 이다(13주 분기)."""
    m = re.match(r"\d{4}년 (\d{1,2})월 분기", fy or "")
    if not m:
        return ""
    mid = (int(m.group(1)) - 2) % 12 + 1
    return f"{(mid - 1) // 3 + 1}Q"


def q_label(end, mid="", q=""):
    """분기말 날짜 -> '2Q26'. **끝난 날이 아니라 기간의 한가운데**로 가른다.

    회계 분기는 달력에 딱 맞지 않는다. 끝난 날로 가르면 이렇게 어긋난다.

      코카콜라  1~3월 분기가 4월 3일에 끝난다  -> 2Q26 (틀림, 1Q26 이 맞다)
      모토로라  4~6월 분기가 7월 4일에 끝난다  -> 3Q26 (틀림, 2Q26 이 맞다)

    수집기가 실제 한가운데(`mid`)를 담아 주면 그걸 쓴다. 없으면 끝나기 45일
    전으로 어림한다 — 13주 분기에는 맞지만 코스트코의 16주 분기에서는 빗나가
    라벨이 겹쳤다. 그래서 `mid` 가 있는 쪽이 옳다.
    """
    if q:
        return q                     # SEC 가 스스로 매긴 것. 그게 정답이다.
    d = date.fromisoformat(mid) if mid else \
        date.fromisoformat(end) - timedelta(days=45)
    return f"{(d.month - 1) // 3 + 1}Q{d.year % 100:02d}"


def h_label(end, mid="", back=85):
    """'1H26'. **반기만 내는 회사는 반기답게 적는다.**

    홍콩에는 분기를 안 내고 반기만 내는 회사가 많다(695종목 중 215). 그걸
    2Q25·4Q25 처럼 분기 이름으로 적으면 사이가 빈 것처럼 보여 헷갈린다.

    한가운데를 담아 준 소스는 그걸 쓰고, 없으면 종료일에서 석 달을 되짚는다
    (반기의 한가운데다). stockanalysis 는 종료일만 준다.
    10~3월 반기는 한가운데가 꼭 12/31 이라 90일을 되짚으면 앞 해 하반기가 됐다 — 줄 안에서는 `unstack` 이 1H 로 밀어 주지만
    **맨 앞 칸**만 '2H21' 로 남아 1H22 가 비었다(12/24 홍콩 3월 결산 38곳). 며칠 덜 되짚는다.
    """
    d = (date.fromisoformat(mid) + timedelta(days=5) if mid      # 한가운데 날(12/30~31)을 준 소스도 같은 까닭으로 닷새 뒤로 본다(12/24 홍콩 4곳)
         else date.fromisoformat(end) - timedelta(days=back))
    return f"{1 if d.month <= 6 else 2}H{d.year % 100:02d}"


def per_index(label):
    """'2Q26'·'1H26' -> 정수. 앞뒤를 견주려면 숫자여야 한다."""
    try:
        n, kind, y = label[0], label[1], label[2:]
        slots = 4 if kind == "Q" else 2 if kind == "H" else 0
        if not slots:
            return None
        return (2000 + int(y)) * slots + int(n) - 1
    except (ValueError, IndexError, AttributeError):
        return None


def per_name(i, kind):
    slots = 4 if kind == "Q" else 2
    return f"{i % slots + 1}{kind}{(i // slots) % 100:02d}"


def unstack(labels, kind="Q"):
    """겹친 분기 이름을 뒤로 밀어 하나씩 떨어뜨린다.

    회계 분기가 달력과 여섯 주쯤 어긋나면 두 분기가 같은 달력 분기에 떨어진다.
    코스트코가 그렇다 — 11월~2월 분기와 2월~5월 분기가 둘 다 1Q26 이 됐다.
    SEC 프레임으로도 안 풀린다. SEC 는 잘 맞아떨어지는 분기에만 프레임을
    매기므로 코스트코는 넷 중 셋만 프레임이 있고, 그 셋만으로는 나머지 하나가
    갈 자리가 없다.

    자료는 종료일 순으로 정렬돼 있으니 **분기 이름도 반드시 뒤로 갈수록 커야
    한다.** 앞엣것보다 작거나 같으면 바로 다음 분기로 민다. 중간이 비어 있는
    것(수집이 덜 된 구간)은 그대로 둔다 — 없는 분기를 지어내지 않는다.
    """
    out, prev = [], None
    for lab in labels:
        i = per_index(lab)
        if i is None:
            out.append(lab)
            continue
        if prev is not None and i <= prev:
            i = prev + 1
        out.append(per_name(i, kind))
        prev = i
    return out


try:
    RT_URL = (HERE / "realtime" / "URL").read_text(encoding="utf-8").strip().rstrip("/")
except OSError:
    RT_URL = ""


def pack_fin(rec, key=""):
    """화면에 실을 것만 골라 담는다. 점은 [라벨, 매출, 영업이익].

    라벨은 받아둔 값을 쓰지 않고 여기서 다시 매긴다 — 종료일만 있으면 되므로
    표기 규칙을 고칠 때 4천 종목을 다시 받지 않아도 된다.
    """
    # marks·yoyo: 사업을 팔아 회사가 기준을 바꾼 자리(점선)와 같은 기준끼리 견준 전년비(data/eu_hand 의 론자, 12/22)
    out = {k: rec[k] for k in ("freq", "eps", "cur", "src", "prLast", "marks", "yoyo") if rec.get(k)}
    if rec.get("freq") in ("Q", "H"):
        pts = drop_midpoints(dedup_points(rec.get("points") or []))
        two_half = False
        if key.startswith("hk:"):   # 일본·미국의 같은 값 두 분기는 다른 탈(분기 하나가 겹쳐 들어옴)이다 — 반기 회사가 아니다
            folded = fold_fake_quarters(pts)
            two_half = folded is not pts        # 갓 상장해 반기가 두 개뿐이면 half_yearly 가 못 알아봐 2Q·4Q 로 섰다(12/24)
            pts = folded
            e = sorted(x["end"] for x in pts if x.get("end"))
            two_half = two_half or (len(e) == 2 and 150 <= (date.fromisoformat(e[1]) - date.fromisoformat(e[0])).days <= 220)
        # **반기만 내는 회사는 반기답게 적는다.** 홍콩에 특히 많다. 점 사이가
        # 반년쯤이면 반기 보고다 — 그걸 2Q25·4Q25 로 적으면 사이가 빈 것처럼
        # 보여 헷갈린다. 화면 쪽은 이미 freq 가 'H' 면 「반기」로 쓰고 전년
        # 대비도 두 기간 전과 견준다.
        kind = "H" if half_yearly(pts) or two_half or rec.get("half_only") else "Q"     # half_only: 반기만 내는데 점이 띄엄띄엄한 곳(fix_cells 의 freq)
        if kind == "H":
            pts = join_quarters(pts)
        out["freq"] = kind
        natural = [(h_label(p["end"], p.get("mid", "")) if kind == "H"
                    else q_label(p["end"], p.get("mid", ""), p.get("q", "")))
                   if p.get("end") else p["label"] for p in pts]
        labs = (run_labels(pts, natural) if kind == "Q" else None) or unstack(natural, kind)
        # **밀린 이름이 제 날짜보다 한 칸 넘게 앞서면 밀기를 그만둔다**(11/03 — 회계연도를 바꾼 퍼거슨, 반기→분기로 바꾼 일본 회사가
        # 겹친 점 때문에 줄줄이 밀려 '2Q28' 같은 미래 분기가 섰다). 그때는 날짜대로의 이름을 쓰고, 같은 이름이 둘이면 뒤엣것을 남긴다.
        now_i = per_index(h_label(date.today().isoformat()) if kind == "H" else q_label(date.today().isoformat()))
        far = any(per_index(a) is not None and per_index(b) is not None and
                  (per_index(a) - per_index(b) > 1 or (now_i is not None and per_index(a) > now_i))
                  for a, b in zip(labs, natural))
        # **한 칸만 밀린 것도 겹친 점 탓이면 그만둔다**(12/24) — 테라다인·럭스퍼·리페이 등 9곳은 몇 해 전 겹친 점 하나 때문에 그 뒤가 모두
        # 밀려 9월 분기가 「4Q26」으로 섰다. 이때 겹친 둘은 뒤엣것이 아니라 truer_point 로 고른다.
        one = not far and labs[-1:] != natural[-1:] and overlapped(pts)
        if far or one:
            keep = {}
            for i, lab in enumerate(natural):
                if one and lab in keep and truer_point(pts[keep[lab]], pts[i]):
                    continue
                keep[lab] = i
            idx = sorted(keep.values())
            pts = [pts[i] for i in idx]
            labs = [natural[i] for i in idx]
            UNSTACK_OFF[0] += 1
        out["points"] = [[lab, p["rev"], p.get("opi")]
                         for lab, p in zip(labs, pts)]
        out["_e2l"] = {p["end"]: lab for lab, p in zip(labs, pts) if p.get("end")}
        # GPM(회원님 12/21 실적 차트) — [첫 분기 이름, 글자열]. 분기 하나에 글자 하나: chr(0x400 + 0.5%p 단위 GPM), 빈 분기는 '.'.
        # 점마다 숫자를 실으면 페이지가 수 MB 늘어 이렇게 줄였다(종목당 수십 바이트). 화면 finGpm 이 되돌린다.
        gq = {}
        for lab, p in zip(labs, pts):
            r = p.get("gpr")
            if r is None and p.get("gp") is not None and p.get("rev"):
                r = p["gp"] / p["rev"]
            pi = per_index(lab)
            if r is not None and pi is not None and -1 <= r <= 1:
                gq[pi] = r
        if len(gq) >= 2:
            a, b = min(gq), max(gq)
            out["gpm"] = [labs[[per_index(x) for x in labs].index(a)],
                          "".join(chr(0x400 + round(gq[i] * 200)) if i in gq else "." for i in range(a, b + 1))]   # 종료일 → 분기 이름(attach_mg 가 쓰고 지운다)
        # 가장 최근 분기의 **종료일**. 점마다 날짜를 실으면 파일이 1MB 늘어나므로
        # 종목당 한 칸만 담는다. 화면은 이걸로 '방금 발표한 분기를 우리가 갖고
        # 있나'를 가린다 — ✓ 를 진하게 달지 말지가 여기서 갈린다.
        last = [p["end"] for p in pts if p.get("end")]
        if last:
            out["last"] = max(last)
        if rec.get("opmFix"):      # 손 기록의 이익률만(영업이익 숫자는 없는 분기 — 앱러빈 옛 분기 = 앱 포함 전사 기준)
            fx = {lab: rec["opmFix"][p["end"]] for lab, p in zip(labs, pts) if p.get("end") in rec["opmFix"]}
            if fx:
                out["opmFix"] = fx
                out["opmNote"] = rec.get("opmNote") or ""
    if rec.get("half"):            # 유럽 반기 회사(scrape_eu.merge_hand) — 분기 매출은 points, 반기 손익은 여기(상세창이 차트를 하나 더 그린다)
        hp = dedup_points(rec["half"])
        out["half"] = {"freq": "H", "cur": rec.get("cur"), "points": [[h_label(p["end"], p.get("mid", "")), p["rev"], p.get("opi")] for p in hp]}
    return out


def overlapped(pts):
    """종료일이 20일 안으로 붙은 두 점이 남아 있나(값이 달라 dedup_points 가 둘 다 둔 것)."""
    ends = sorted(date.fromisoformat(p["end"]) for p in pts if p.get("end"))
    return any((b - a).days <= 20 for a, b in zip(ends, ends[1:]))


def truer_point(a, b):
    """같은 분기의 두 점 중 앞엣것(a)이 진짜인가. 영업이익이 있는 쪽 → 월말에 가까운 쪽 → 뒤엣것.
    테라다인 2020-03-31 의 494.1(영업이익 없음)은 1Q19 값이 잘못 온 것이고, 리페이 2019-07-10 은 합병한 날이다."""
    if (a.get("opi") is None) != (b.get("opi") is None):
        return b.get("opi") is None

    def off(p):                                                  # 가장 가까운 월말까지 며칠
        d = date.fromisoformat(p["end"])
        nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
        return min((nxt - d).days - 1, d.day)
    return off(a) < off(b)


def dedup_points(pts):
    """**같은 분기가 종료일만 하루이틀 달리 두 번 들어온 것을 하나로**(11/03 내셔널프레스토 NPK: SEC 가 같은 분기를 9/30 과
    10/1 로 두 번 줘서 `unstack` 이 뒤 분기 이름을 하나씩 밀었다 — 최신 분기가 '1Q30' 이 됐다). 종료일이 20일 안이면 같은 분기로
    보고, 매출이 같거나(1% 안) 한쪽이 비면 영업이익이 있는 쪽 하나만 남긴다. 값이 다르면 둘 다 둔다(진짜 다른 기간일 수 있다)."""
    out = []
    for p in sorted((q for q in pts if q.get("end")), key=lambda q: q["end"]):
        if out:
            a = out[-1]
            try:
                close = (date.fromisoformat(p["end"]) - date.fromisoformat(a["end"])).days <= 20
            except ValueError:
                close = False
            ra, rb = a.get("rev") or 0, p.get("rev") or 0
            if close and (not ra or not rb or abs(ra - rb) <= 0.01 * max(abs(ra), abs(rb))):
                keep = p if (p.get("opi") is not None and a.get("opi") is None) or (ra == 0 and rb) else a
                out[-1] = dict(keep, end=max(a["end"], p["end"]) if keep is p else a["end"])
                DEDUP_N[0] += 1
                continue
        out.append(p)
    return out + [q for q in pts if not q.get("end")]


DEDUP_N = [0]
UNSTACK_OFF = [0]
MID_N = [0]


def drop_midpoints(pts):
    """**분기 끝과 분기 끝 사이에 낀 날의 점을 뺀다**(12/24). 합병·법정관리를 벗어난 날(발라리스 2021-04-30 · 아이하트 2019-05-01 ·
    매그놀리아 2018-07-30)에 끊긴 점이 하나 끼면 그 뒤 분기 이름이 모두 한 칸씩 밀려 9월 분기가 「4Q26」으로 섰다. 앞뒤 두 점이
    스스로 석 달 간격이면 사이의 점은 분기가 아니다. **끝날이 열흘 안인데 값이 다른 두 점**도 한 분기다(테라다인 2020-03-31 에 전년 값을 단
    공시 · 웨이트와처스 6/24 까지의 토막과 6/30 까지의 온 분기 · 리페이 6/30 과 합병한 7/10) — `truer_point`(영업이익이 붙은 쪽, 둘 다
    있으면 월말에 가까운 쪽)를 남긴다."""
    q = sorted((p for p in pts if p.get("end")), key=lambda p: p["end"])
    e = [date.fromisoformat(p["end"]) for p in q]
    bad = set()
    for i in range(1, len(q)):
        if (e[i] - e[i - 1]).days <= 10 and i - 1 not in bad:
            bad.add(i if truer_point(q[i - 1], q[i]) else i - 1)
    for i in range(1, len(q) - 1):
        if i in bad:
            continue
        a = i - 1
        while a > 0 and a in bad:
            a -= 1
        # 낀 점도 제 줄이 있으면(석 달 앞이나 뒤에 이웃) 결산 달을 바꾼 회사의 두 줄이 겹친 것이다(이머전·오라메드) — 건드리지 않는다
        if 84 <= (e[i + 1] - e[a]).days <= 98 and (e[i] - e[a]).days >= 7 and (e[i + 1] - e[i]).days >= 7 and \
                not any(84 <= abs((d - e[i]).days) <= 98 for d in e):
            bad.add(i)
    if not bad:
        return pts
    MID_N[0] += len(bad)
    gone = {id(q[i]) for i in bad}
    return [p for p in pts if id(p) not in gone]


def run_labels(pts, natural):
    """**석 달쯤씩 이어진 분기는 이름도 한 칸씩 이어지게 붙인다**(12/24). 날짜 하나하나로 따로 지으면 16·12·12·12주 회사는 두 분기가 같은
    이름이 되고, `unstack` 이 뒤로 민 뒤로는 줄줄이 한 칸씩 앞섰다(크로거 8~11월 분기가 「4Q26」 — 3Q26 이 맞다). 이어진 줄을 통째로
    놓되, 날짜로 지은 이름과 가장 많이 맞는 자리에 놓는다. 결산 달을 바꿔(또는 옛 소스가 끝날을 한 달 늦게 적어) 두 줄이 한 칸 겹치면
    **앞줄을 한 칸 당긴다** — 뒷줄을 밀면 지금 분기 이름이 틀린다(가키야스 8~10월이 「4Q26」). 이을 수 없으면 None(예전 방식)."""
    idx = [per_index(x) for x in natural]
    if any(i is None for i in idx) or not all(p.get("end") for p in pts):
        return None
    e = [date.fromisoformat(p["end"]) for p in pts]
    runs, s = [], 0
    for i in range(1, len(e) + 1):
        if i == len(e) or not 70 <= (e[i] - e[i - 1]).days <= 125:
            off = sorted(idx[j] - j for j in range(s, i))
            base = off[len(off) // 2] if len(off) % 2 else off[len(off) // 2 - 1]
            runs.append([base + j for j in range(s, i)])
            s = i
    for i in range(len(runs) - 2, -1, -1):
        k = sum(len(r) for r in runs[:i + 1])                      # 뒷줄의 첫 점
        if runs[i][-1] == runs[i + 1][0] and (e[k] - e[k - 1]).days >= 45:
            runs[i] = [x - 1 for x in runs[i]]
    out = [x for r in runs for x in r]
    if any(b <= a for a, b in zip(out, out[1:])) or any(abs(a - b) > 1 for a, b in zip(out, idx)):
        return None
    return [per_name(i, "Q") for i in out]


FAKE_Q = [0]


def fold_fake_quarters(pts):
    """**반을 갈라 만든 가짜 분기를 반기로 되돌린다**(회원님 12/11 — "홍콩이 왜 1H 가 아니라 2Q 냐").

    stockanalysis 는 반기만 내는 홍콩 회사(중신그룹·스무어 등)도 분기 칸을 채운다 — 상반기를 반으로 갈라 1Q·2Q 에 **똑같은
    값**을 넣고, 하반기는 9개월·연간에서 빼서 3Q·4Q 를 만든다(3Q 가 음수인 엉터리도 나온다). 회사가 낸 적 없는 숫자다.
    최근 여섯 점 안에서 같은 반기의 두 분기(1·2 또는 3·4)가 매출이 정확히 같으면 그 회사는 반기 회사로 보고,
    반기마다 두 분기를 더해 한 점으로 만든다. 한 분기만 있는 반기는 버린다 — 반쪽짜리를 반기라고 적지 않는다."""
    q = [p for p in pts if p.get("end") and p.get("rev") is not None]
    if len(q) < 4:
        return pts
    def half(p):     # (반기, 그 반기의 몇째 분기) — 분기 가운데 날로 가른다
        mid = date.fromisoformat(p["end"]) - timedelta(days=45)
        return (mid.year, mid.month > 6), (mid.month - 1) // 3 % 2
    eq = 0
    recent = q[-6:]   # 최근 1년 반만 본다 — 상장 전 옛 기간만 갈라 둔 분기 회사(CRH·토스트)는 그대로 분기다
    for a, b in zip(recent, recent[1:]):
        (ha, ia), (hb, ib) = half(a), half(b)
        gap = (date.fromisoformat(b["end"]) - date.fromisoformat(a["end"])).days
        if ha == hb and ia == 0 and ib == 1 and 80 <= gap <= 100 and a["rev"] == b["rev"] and a["rev"]:
            eq += 1
    if not eq:
        return pts
    groups = {}
    for p in q:
        groups.setdefault(half(p)[0], []).append(p)
    out = []
    for h in sorted(groups):
        g = groups[h]
        if len(g) != 2:
            continue
        a, b = sorted(g, key=lambda p: p["end"])
        # 매출총이익·순이익도 같이 더한다 — 뒤 분기 것만 남아 GPM 이 반 토막이었다(12/24, 즈푸 1H26 6% → 11.5%. 17곳)
        both = lambda k: a[k] + b[k] if a.get(k) is not None and b.get(k) is not None else None
        # 두 분기의 GPM 이 30%p 넘게 다르면 소스가 한쪽에 매출을 그대로 넣은 것이다(스무얼 3Q 100% · 4Q -106%) — 비워 두면 동방재부 반기 값이 든다.
        # 그 칸의 영업이익까지 매출총이익 그대로면(비용이 하나도 없다) 영업이익도 비운다(스무얼 2H25 -60% 로 섰다. 반기 보고서로는 9%)
        gp, op = both("gp"), both("opi")
        if gp is not None and abs(a["gp"] / a["rev"] - b["gp"] / b["rev"]) > 0.3:
            gp = None
            if any(x["gp"] > 0.9 * x["rev"] and x.get("opi") is not None and abs(x["opi"] - x["gp"]) < 0.01 * x["rev"] for x in (a, b)):
                op = None
        out.append({**{k: v for k, v in b.items() if k != "gpr"}, "rev": a["rev"] + b["rev"], "opi": op, "gp": gp,
                    "ni": both("ni"), "label": "", "mid": "", "q": ""})
    FAKE_Q[0] += 1
    return out


def half_yearly(pts):
    """점 사이가 반년쯤인가. 가운뎃값으로 본다 — 한두 군데 비어도 흔들리지 않게.

    섞여 있는 회사가 있다(분기로 갈아탄 곳). 그럴 때는 분기로 둔다 — 반기로
    적으면 최근에 낸 분기 둘이 한 칸에 겹친다.
    """
    ends = sorted(p["end"] for p in pts if p.get("end"))
    if len(ends) < 3:
        return False
    gaps = sorted((date.fromisoformat(b) - date.fromisoformat(a)).days
                  for a, b in zip(ends, ends[1:]))
    return 150 <= gaps[len(gaps) // 2] <= 220


def join_quarters(pts):
    """반기 회사 줄에 섞인 진짜 분기를 둘씩 더해 반기로(12/24 허치메드 HCM: SEC 가 준 2018~19 분기 여덟 칸이 반기 이름을 달고 뒤 분기
    값만 남아 1H18 이 반 토막이었다 — 49.9 → 102.2백만 달러). 분기인지는 기간 가운데 날(mid)로 안다. 짝이 없으면 버린다."""
    d = date.fromisoformat
    is_q = lambda p: p.get("end") and p.get("mid") and 30 <= (d(p["end"]) - d(p["mid"])).days <= 60
    qs = {}
    for p in pts:
        if is_q(p):
            m = d(p["mid"])
            qs.setdefault((m.year, m.month > 6), []).append(p)
    if not any(len(g) == 2 for g in qs.values()):
        return pts
    out = [p for p in pts if not is_q(p)]
    for g in qs.values():
        if len(g) == 2:
            a, b = sorted(g, key=lambda p: p["end"])
            both = lambda k: a[k] + b[k] if a.get(k) is not None and b.get(k) is not None else None
            out.append({"end": b["end"], "label": "", "rev": both("rev"), "opi": both("opi"), "gp": both("gp"), "ni": both("ni")})
    return sorted(out, key=lambda p: p.get("end") or "")


FPI_HALF_SKIP = [0]


def _coarser_than_base(v, base):
    """6-K 기록(v)의 점 간격이 반년 이상인데 이미 가진 줄(base)은 분기인가."""
    if not base or base.get("freq") != "Q":
        return False
    b = sorted(p["end"] for p in base.get("points") or [] if p.get("end") and p.get("rev"))
    e = sorted(p["end"] for p in v.get("points") or [] if p.get("end") and p.get("rev"))
    if len(b) < 8 or len(e) < 2:
        return False
    gap = lambda xs: sorted((date.fromisoformat(y) - date.fromisoformat(x)).days for x, y in zip(xs, xs[1:]))
    gb, ge = gap(b), gap(e)
    return gb[len(gb) // 2] <= 125 and ge[len(ge) // 2] >= 150


JP_OPI = {}          # 일본 {종목: {종료일: 결산단신 누계에서 뺀 분기 영업이익}} — 사업부 이익 검산(segop)이 화면 값과 함께 본다


def load_fin():
    """따로 받아둔 실적 수치(매출·영업이익 시계열, 발표 완료 여부).

    출처가 셋이다. 미국은 SEC(financials.json), 일본·홍콩은 stockanalysis
    (financials_intl.json), 그리고 일본은 **발표 당일치를 TDnet**에서 따로
    받는다(financials_jp.json). 열쇠는 `시장:코드` 로 맞춘다 — 일본 8035 와
    홍콩 08035 는 다른 회사이므로 코드만으로는 가를 수 없다.
    """
    from scrape_fin_intl import stocks_of
    out = {}
    # financials_fpi.json 은 미국 상장 **외국 기업**(아메르스포츠·HSBC…)의
    # 6-K·20-F 에서 뽑은 수치다. 그들은 10-Q 를 안 내 SEC 쪽이 비고
    # stockanalysis 는 며칠 늦다 — 실제로 8/18 아침에 발표한 6월 분기가 그날
    # 저녁까지 안 실렸다. merge_fin 이 깊은 쪽을 뼈대로 삼고 빠진 최근 분기를
    # 메우므로, 이 파일은 '가장 빠른 최근 분기' 몫이다.
    for name, prefix in (("financials.json", "us:"),
                         ("financials_intl.json", ""),
                         ("financials_fpi.json", ""),
                         ("financials_jp.json", ""),
                         ("financials_kr.json", ""),
                         ("financials_eu.json", "")):       # 유럽 — scrape_eu.py(열쇠 eu:코드)       # 한국 — kr_pack.py 가 만든다(열쇠 kr:코드, 원)
        p = HERE / "data" / name
        if not p.exists():
            continue
        try:
            got = stocks_of(p)                    # 해외 실적은 그날 바뀐 회사(financials_intl_new.json)까지 얹어 준다
        except (ValueError, OSError) as e:
            print(f"  ! {name} 읽기 실패: {e}")
            continue
        for k, v in got.items():
            # 예전 financials.json 은 열쇠가 'AAPL' 이었다. 'us:' 를 붙여 옮긴다.
            key = k if ":" in k else prefix + k
            # **반기 값을 분기 줄에 끼우지 않는다**(11/10 MT 2Q21 = 355억 — 상반기 누계가 분기 칸에 앉아 있었다. BUD·NAT·CRNT 도).
            # financials_fpi 에는 '분기가 하나도 안 나오는 회사'의 상반기·하반기 점이 들어 있는데(scrape_seg_sec.quarterly), 같은 회사를
            # stockanalysis 는 분기로 준다. merge_fin 은 '없는 종료일'만 메우므로 stockanalysis 20분기 앞의 반기 값이 그대로 분기 칸에 섰다.
            # 6-K 쪽 점 간격이 반년 이상이고 이미 가진 줄이 분기면 그 기록은 안 합친다. 틀린 값보다 빈칸.
            if name == "financials_fpi.json" and _coarser_than_base(v, out.get(key)):
                FPI_HALF_SKIP[0] += 1
                continue
            out[key] = merge_fin(out.get(key), v)
    if FPI_HALF_SKIP[0]:
        print(f"  financials_fpi.json: 분기 회사에 반기·연간 간격 점이라 안 합친 종목 {FPI_HALF_SKIP[0]:,}")
    for key, v in hand_fin().items():            # 공시 원문에서 손으로 옮긴 분기(앤트로픽 — 상장 서류) · 공식 값이 오면 그쪽이 이긴다
        cur = out.get(key)
        got = merge_fin(cur if cur and cur.get("points") else None, v)
        if cur and cur.get("eps") and not got.get("eps"):
            got = dict(got, eps=cur["eps"])
        if v.get("opmFix"):
            got = dict(got, opmFix=v["opmFix"], opmNote=v.get("opmNote", ""))
        out[key] = got
    halved, jpfix = [0, 0, 0], jp_fin_fix()
    for key, v in jp_old_fin().items():          # 1Q18 부터 — 비어 있는 옛 분기만 메운다(rank 가 가장 낮다)
        out[key] = merge_fin(jp_unhalf(out.get(key), v, halved, set((jpfix.get("win") or {}).get(key) or ())), v)
        JP_OPI[key] = {p["end"]: p["opi"] for p in v["points"] if p.get("opi") is not None}
    for key, ends in (jpfix.get("drop") or {}).items():       # 결산월을 바꾸며 겹치거나 다섯 달짜리가 된 점
        if out.get(key):
            out[key] = dict(out[key], points=[p for p in out[key]["points"] if p.get("end") not in ends])
    print(f"  반기를 둘로 나눈 가짜 분기 → 결산단신 값(일본): {halved[0]:,}종목 · {halved[1]:,}칸 · 결산단신이 이기는 칸 {halved[2]:,} · 영업이익을 회사 발표값으로 {JP_OPI_FIX[0]:,}칸")
    for key, v in jp_wiki_fin().items():         # 분기가 아예 끊긴 회사(만다라케 2652) — 손으로 뜬 스냅샷, 빈 분기만
        cur = out.get(key)
        # 가진 것이 몇 년 전에 끝났으면(stockanalysis 가 2006~2010 만 준 2652) 그 옛 줄은 버리고 새로 세운다.
        if cur and last_end(cur) < v["points"][0]["end"][:4]:
            cur = None
        out[key] = merge_fin(cur, v)
    try:
        hk_long_fin(out)
    except Exception as e:                        # noqa: BLE001  — 이것 때문에 페이지가 안 만들어지면 안 된다
        print(f"  ! 홍콩 긴 이력 붙이기 실패: {e!r}")
    try:
        load_fpi_pr(out)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 외국 기업 보도자료 수치 붙이기 실패: {e!r}")
    def tidy_gp():                                # 말이 안 되는 GPM 비우기(12/22, gp_clean.py) — 채우기 앞뒤로
        import gp_clean
        n = 0
        for k, r in out.items():
            if r.get("points") and any((g := gp_clean.ratio(p)) is not None and (g > .9995 or g < -1) for p in r["points"]):
                r["points"] = [dict(p) for p in r["points"]]
                n += gp_clean.clean(r["points"], k[:2] != "us")
        return n
    try:
        n0 = tidy_gp()
    except Exception as e:                        # noqa: BLE001
        n0 = 0
        print(f"  ! GPM 다듬기 실패: {e!r}")
    def us_gp1(again=False):
        try:                                          # 원가를 회사 고유 항목으로 내는 미국 회사의 GPM(12/22, scrape_gp_us.py) — 빈 분기만
            from scrape_gp_us import fill
            for sym, r in json.loads((HERE / "data" / "gp_us.json").read_text(encoding="utf-8"))["stocks"].items():
                if out.get("us:" + sym, {}).get("freq") == "Q":
                    out["us:" + sym]["points"] = [dict(p) for p in out["us:" + sym]["points"]]
                    fill(out["us:" + sym]["points"], r["q"], None if again else r.get("over"))
        except Exception as e:                        # noqa: BLE001
            print(f"  ! 미국 GPM(고유 항목) 붙이기 실패: {e!r}")
    us_gp1()
    try:                                          # 일본 결산단신 첨부 손익계산서의 GPM(12/22, scrape_gp_jp.py) — 빈 분기와 원문과 다른 칸
        import scrape_gp_jp
        gj, fixed = json.loads((HERE / "data" / "gp_jp.json").read_text(encoding="utf-8"))["stocks"], 0
        for code, r in {**{c: {"q": {}} for c in scrape_gp_jp.NONE}, **gj}.items():
            if out.get("jp:" + code, {}).get("freq") == "Q":
                out["jp:" + code]["points"] = [dict(p) for p in out["jp:" + code]["points"]]
                fixed += scrape_gp_jp.put(out["jp:" + code]["points"], code, r["q"], r.get("v"))
        print(f"  일본 GPM: 원문으로 바꾼 칸 {fixed}")
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 일본 GPM 붙이기 실패: {e!r}")
    def us_gp2(again=False):
        try:                                          # 한 번 채운 옛 분기(두 시장 상장·외국 회사 공시, 12/22)
            from scrape_gp_us import fill
            for k, q in json.loads((HERE / "data" / "gp_fill.json").read_text(encoding="utf-8"))["stocks"].items():
                if out.get(k, {}).get("freq") == "Q":
                    out[k]["points"] = [dict(p) for p in out[k]["points"]]
                    fill(out[k]["points"], q)
        except Exception as e:                        # noqa: BLE001
            print(f"  ! GPM 옛 분기 붙이기 실패: {e!r}")
        try:                                          # 미국 빈 GPM — SEC 공시 원자료·보도자료·상장 서류에서 찾은 것(12/24, data/gp_notes_us.json) — 빈 분기만
            import gp_clean
            from scrape_gp_us import fill_notes
            n = 0
            for sym, r in json.loads((HERE / "data" / "gp_notes_us.json").read_text(encoding="utf-8"))["stocks"].items():
                pts = (out.get("us:" + sym) or {}).get("points")
                if pts and out["us:" + sym].get("freq") == "Q":
                    pts = out["us:" + sym]["points"] = [dict(p) for p in pts]
                    gp_clean.clean(pts)                   # 위에서 붙은 값 가운데 말이 안 되는 칸(니소스 4Q18 100%)부터 비워야 바른 값이 앉는다
                    n0 = sum(p.get("gpr") is not None for p in pts)
                    fill_notes(pts, r)
                    n += sum(p.get("gpr") is not None for p in pts) - n0
            print(f"  미국 빈 GPM(공시 원자료{'·되살린 옛 분기' if again else ''}): {n:,}칸")
        except Exception as e:                        # noqa: BLE001
            print(f"  ! 미국 빈 GPM(공시 원자료) 붙이기 실패: {e!r}")
    us_gp2()
    try:                                          # 홍콩 빈 GPM — 받아 둔 동방재부 毛利 누계(12/22, gp_hk.py)
        import gp_hk
        n = 0
        for k, r in json.loads((HERE / "data" / "financials_hk_em.json").read_text(encoding="utf-8"))["stocks"].items():
            pts = (out.get(k) or {}).get("points")
            if k not in HK_CN_LINE and pts and r.get("cum") and any(p.get("rev") and p.get("gp") is None and p.get("gpr") is None for p in pts):
                out[k]["points"] = [dict(p) for p in pts]
                n += gp_hk.fill(out[k]["points"], r["cum"])
        import gp_clean
        mx = 0
        for k, r in json.loads((HERE / "data" / "financials_hk_em.json").read_text(encoding="utf-8"))["stocks"].items():
            if k not in HK_CN_LINE and r.get("cum") and (out.get(k) or {}).get("points"):
                out[k]["points"] = [dict(p) for p in out[k]["points"]]
                mx += gp_clean.mixed(out[k]["points"], r["cum"])
        print(f"  홍콩 빈 GPM: {n:,}칸 · 보고 기준이 섞여 비운 칸 {mx:,}")
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 홍콩 GPM 붙이기 실패: {e!r}")
    try:                                          # 공시에서 읽은 옛 기간·GPM(12/24, data/seg_hand 의 "fin") — 빈 칸만
        fin_from_seg_hand(out)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 공시에서 읽은 옛 실적 붙이기 실패: {e!r}")
    try:                                          # 소스가 20분기만 주어 밀려난 옛 분기(data/financials_intl_old.json, 12/24) — 손값까지 앉은 뒤 빈 분기만
        print(f"  해외 실적에서 밀려난 옛 분기: {intl_old_fin(out, jpfix.get('drop') or {}):,}칸")
        us_gp1(True)                              # 되살린 옛 분기(3Q21 …)는 위의 GPM 채우기가 끝난 뒤에 붙어 비어 있다 — 빈 칸만 한 번 더
        us_gp2(True)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 밀려난 옛 분기 붙이기 실패: {e!r}")
    try:                                          # 손익계산서에 '영업이익' 줄이 없는 미국 회사(일라이 릴리·엑슨모빌·IBM)의 옛 영업이익(12/24, data/op_old_us.json)
        n = 0
        for k, r in json.loads((HERE / "data" / "op_old_us.json").read_text(encoding="utf-8"))["stocks"].items():
            if (out.get(k) or {}).get("freq") != "Q" or not out[k].get("points"):
                continue
            q, pts = {date.fromisoformat(e): v for e, v in r["q"].items()}, [dict(p) for p in out[k]["points"]]
            for p in pts:
                if p.get("opi") is None and p.get("rev") is not None and p.get("end"):
                    e = date.fromisoformat(p["end"])
                    x = min(q, key=lambda d: abs((d - e).days))
                    if abs((x - e).days) <= 7:    # 매출은 화면 값 그대로 — 비어 있는 영업이익만
                        p["opi"] = q[x]
                        n += 1
            out[k]["points"] = pts
        print(f"  미국 옛 영업이익(신고 항목으로 셈): {n:,}칸")
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 미국 옛 영업이익 붙이기 실패: {e!r}")
    try:                                          # 홍콩·본토 동시 상장 증권·보험사는 본토 분기보고서 기준 하나로(12/24, hk_fin_a.py)
        import hk_fin_a
        cn = json.loads((HERE / "data" / "financials_cn_a.json").read_text(encoding="utf-8")).get("stocks") or {}
        who, n1 = hk_fin_a.apply(out, cn, q_label, HK_SHORT)
        print(f"  홍콩 금융회사를 본토 분기 기준으로: 바꾼 곳 {len(who['바꾼'])} · 빈 분기만 이은 곳 {len(who['이은'])} · {n1:,}분기")
    except Exception as e:                        # noqa: BLE001
        print(f"  !!!!! 홍콩 금융회사 본토 기준 실패: {e!r} !!!!!")
    try:                                          # 이미 실려 있던 틀린 칸을 공시 값으로(12/24, fixcells.py · data/fix_cells.json) — 자동 수집보다 이긴다
        recs = fixcells.load()
        since = {k: min((p["end"] for p in out[k]["points"] if p.get("end")), default="") for k in recs
                 if k.startswith("hk:") and k not in HK_SHORT and (out.get(k) or {}).get("points")}
        n1 = fixcells.fin_raw(out, recs)
        for k, e in since.items():                # 고치면서 앞쪽 반기까지 붙은 회사(CR홀딩스) — '정체·적자' 규칙은 붙기 전 기간의 바른 값으로 잰다
            if any(p.get("end") and p["end"] < e for p in out[k]["points"]):
                HK_SHORT[k] = dict(out[k], points=[p for p in out[k]["points"] if p.get("end", "") >= e])
        n2, who = fixcells.drop_twins(out, lambda q: fold_fake_quarters(q) is not q)
        print(f"  틀린 실적 칸을 공시 값으로: {n1:,}칸 · 반기를 둘로 나눈 가짜 분기 뺌: {n2:,}분기({len({w[0] for w in who}):,}곳)")
    except Exception as e:                        # noqa: BLE001
        print(f"  !!!!! 틀린 칸 고치기 실패: {e!r} !!!!!")
    try:                                          # 총매출이 뒤늦게 채워진 분기의 사업부까지(그라비티 3Q21, 12/24)
        load_fpi_co(out)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 외국 기업 사업부 다시 붙이기 실패: {e!r}")
    try:
        print(f"  말이 안 되는 GPM 비움: 채우기 전 {n0:,}칸 · 뒤 {tidy_gp():,}칸")
    except Exception as e:                        # noqa: BLE001
        print(f"  ! GPM 다듬기 실패: {e!r}")
    return out


FPI_UV = {}                     # 열쇠 -> {종료일} — **검산을 못 통과했지만 회원님 지시(11/11 "일단 실어봐")로 싣는 칸**. 화면이 분기 이름에 '?' 를 단다
FPI_FILL = {}                   # 열쇠 -> {종료일: 그 분기 총매출} — 회사 단위로 읽어 빈칸을 메운 칸(ai_jp_co). 헌 줄이 어긋나 있으면 갈아 끼운다
FPI_SEG = {}                    # 열쇠 -> {종료일: {사업부: 값}} — 검산을 통과한 분기만(load_fpi_seg 가 SEG 에 싣는다)


def _fy_quarters(end, step=3):
    """회계연도 끝 날짜 -> 그 해의 분기(반기) 종료일 넷(둘)."""
    e, out = date.fromisoformat(end), []
    for i in range(12 // step):
        y, m = e.year, e.month - step * i
        while m <= 0:
            y, m = y - 1, m + 12
        last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        out.append(last if e.day >= 28 else date(y, m, min(e.day, last.day)))
    return out


def half_twin(x, y):
    """두 칸이 한 반기를 둘로 나눈 것인가 — 매출·영업이익·순이익이 모두 같거나, 같은 비율(반기 값에 두 분기의 환율을 따로 곱한 것)이다."""
    a, b = x.get("rev"), y.get("rev")
    t = [(x[f], y[f]) for f in ("opi", "ni") if x.get(f) is not None and y.get(f) is not None]
    if not a or not b or not t or not 0.9 < a / b < 1.11 or (a != b and len(t) < 2):
        return False
    return all(abs(p - q * a / b) <= 2 + 2e-6 * abs(p) for p, q in t)


def intl_old_fin(out, dropped):
    """stockanalysis 는 최근 20분기만 준다 — 새 분기가 들어올 때마다 맨 앞 분기가 우리 자료에서도 사라졌다. 저장소의 옛 판에서 되살린 값
    (통화가 같고 겹치는 분기 매출이 맞는 회사만, data/financials_intl_old.json). 앞으로는 수집기가 스스로 남긴다(scrape_fin_intl.keep_old).
    바로 뒤 분기(next — 옛 판과 지금 자료에 다 있는 첫 분기)의 매출이 화면 값과 2% 안에서 같을 때만 잇는다: 손값·본토 기준으로 갈아 끼운 회사에 딴 기준을 붙이지 않는다."""
    n, day = 0, date.fromisoformat
    raw = json.loads((HERE / "data" / "financials_intl.json").read_text(encoding="utf-8")).get("stocks") or {}
    last_seen = {k: {p["end"] for p in (r.get("points") or [])[:2] if p.get("end")} for k, r in raw.items()}
    for k, r in json.loads((HERE / "data" / "financials_intl_old.json").read_text(encoding="utf-8")).items():
        f = out.get(k)
        if f and f.get("freq") == "Q" and fold_fake_quarters(f.get("points") or []) is (f.get("points") or []):
            # 반기만 내던 회사의 반기를 둘로 나눈 가짜 분기(매출·영업이익·순이익이 앞뒤 칸과 같다). 온전한 짝은 뒤의 drop_twins 가 두 칸 다 빼지만,
            # 짝을 잃고 홀로 선 반쪽(지리자동차 2Q21 — 바로 뒤가 짝이고 앞은 끊겼다)과 환율만 다르게 곱한 짝은 못 알아본다 — 여기서 뺀다
            now = {p["end"] for p in (raw.get(k) or {}).get("points") or [] if p.get("end")}
            seq = sorted([p for p in r["points"] if p["end"] not in now] + [p for p in (raw.get(k) or {}).get("points") or [] if p.get("end")], key=lambda p: p["end"])
            near = lambda x, y: 60 <= (day(y["end"]) - day(x["end"])).days <= 130
            out_ = set()
            for i, (x, y) in enumerate(zip(seq, seq[1:])):
                if x["end"] not in now and near(x, y) and half_twin(x, y):
                    if x["rev"] != y["rev"]:
                        out_ |= {x["end"], y["end"]}
                    if i and seq[i - 1]["end"] not in now and not half_twin(seq[i - 1], x) and (i == 1 or not near(seq[i - 2], seq[i - 1])):
                        out_.add(seq[i - 1]["end"])
            if out_:
                r = dict(r, points=[p for p in r["points"] if p["end"] not in out_])
        if not f or f.get("freq") not in ("Q", "H") or (f.get("cur") or "") != (r.get("cur") or ""):
            continue
        have, (e0, rev0) = {day(p["end"]): p for p in f.get("points") or [] if p.get("end")}, r["next"]
        hit = next((p for e, p in have.items() if abs((e - day(e0)).days) <= 10), None)
        if not hit or not hit.get("rev") or abs(rev0 / hit["rev"] - 1) > 0.02:
            continue
        lo, hi, add, at = (60, 130, [], sorted(have)) if f["freq"] == "Q" else (150, 215, [], sorted(have))
        for p in sorted(r["points"], key=lambda p: p["end"], reverse=True):          # 뒤에서 앞으로 한 칸씩 — 사이가 빈 채로 잇지 않는다
            e = day(p["end"])
            # 매출이 띄엄띄엄 있는 회사(콤퓨젠·아킷)는 앞뒤가 한 해씩 빈다 — 바로 전 판까지 화면에 있던 분기(원자료의 첫 분기)면 550일까지 잇는다
            far = 550 if p["end"] in last_seen.get(k, ()) else hi
            if p["end"] not in (dropped.get(k) or ()) and all(abs((e - h).days) > 20 for h in at) and any(lo <= (h - e).days <= far for h in at):
                add.append(dict(p))
                at.append(e)
        if add:
            out[k] = dict(f, points=sorted(f["points"] + add, key=lambda p: p.get("end") or ""))
            n += len(add)
    return n


def load_fpi_pr(out):
    """미국 상장 **외국 기업**의 옛 분기 — 6-K 보도자료 표에서 읽은 총매출·사업부(ai_fpi.py → data/fpi_pr.json).

    회원님(11/10): SE 가 "거의 다 빈칸". 10-Q 를 안 내는 회사는 stockanalysis 20분기(3Q21~)가 전부라 그 앞은 총매출부터 없었다.
    **검산을 통과한 분기만** 싣는다 — 있는 값은 안 덮는다.
      · 이미 가진 분기 총매출과 2% 안(수집기가 이미 걸렀다 — 여기서 한 번 더)
      · 없는 분기는 그 회계연도 **네 분기 합 = 20-F 연간 매출(1.5% 안)** 이거나 **두 공시가 같은 값(0.5% 안)**일 때만"""
    p = HERE / "data" / "fpi_pr.json"
    if not p.exists():
        return
    try:
        stocks = json.loads(p.read_text(encoding="utf-8")).get("stocks") or {}
        raw_us = json.loads((HERE / "data" / "financials.json").read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError) as e:
        print(f"  ! fpi_pr.json 읽기 실패: {e}")
        return
    try:
        co = json.loads((HERE / "data" / "fpi_co.json").read_text(encoding="utf-8")).get("stocks") or {}
    except (ValueError, OSError):
        co = {}
    n_fin = n_co = 0
    for key in list(stocks) + [k for k in co if k not in stocks]:
        st = stocks.get(key) or {"cur": co[key].get("cur"), "q": {}}
        q = {e: list(lst) for e, lst in (st.get("q") or {}).items() if lst}
        # 회사 단위로 읽은 쪽(fpi_co)이 본 총매출 — 장마다 읽은 값이 없는 분기에만 후보로 넣는다. 싣는 조건은 아래와 같다(연간 합·두 번 같은 값).
        for e, x in ((co.get(key) or {}).get("q") or {}).items():
            if x.get("pend") and x.get("rev") and (co[key].get("cur") or "") == (st.get("cur") or "") and \
                    (e not in q or (x.get("rev2") and not any(r_.get("seg") for r_ in q[e])
                                    and abs((q[e][-1].get("rev") or 0) / x["rev"] - 1) > 0.05)):   # 두 공시로 확인된 값은 옛 수집기 값(단위 틀림 — 넷이즈)을 이긴다
                # rev2 = 1년 뒤 공시의 '전년 동기' 칸에서 같은 값을 다시 찾았다(ai_fpi_co.confirm_pend) — '두 공시가 같은 값' 규칙에 걸리게 두 벌로 넣는다
                q[e] = [{"a": "co", "d": "", "rev": x["rev"]}] * (2 if x.get("rev2") else 1)
        if not q:
            continue
        f = out.get(key) or {}
        if f and (f.get("freq") not in ("Q", "H") or (f.get("cur") or "") != (st.get("cur") or "")):
            continue
        step = 6 if f.get("freq") == "H" else 3
        have = {x["end"]: x["rev"] for x in f.get("points") or [] if x.get("end") and x.get("rev")}
        ann = raw_us.get(key.split(":")[1]) or {}
        ann_ok = ann.get("freq") == "A" and (ann.get("cur") or "") == (st.get("cur") or "")
        # **단위를 놓친 답을 바로잡는다**(11/10 첫 시험: 핀둬둬·넷이즈 표는 '천 위안'인데 AI 가 단위 1 로 적어 1000배 작았다 — 단위 문구가
        # 표 밖에 있었다). 다시 묻지 않고, 1·천·백만 배 가운데 **20-F 연간 매출과 자릿수가 맞는 것**을 고른다. 맞는 것이 없으면 그대로(검산이 버린다).
        if ann_ok:
            ys = {a["end"][:4]: a["rev"] for a in ann.get("points") or [] if a.get("end") and a.get("rev")}
            pairs = [(lst[-1]["rev"], ys[e[:4]]) for e, lst in q.items() if e not in have and e[:4] in ys]
            if pairs:
                sc = max((1, 1e3, 1e6), key=lambda k_: sum(1 for v, a in pairs if 0.1 <= v * k_ / a <= 0.5))
                if sc != 1 and sum(1 for v, a in pairs if 0.1 <= v * sc / a <= 0.5) >= 0.8 * len(pairs):
                    q = {e: ([dict(x, rev=x["rev"] * sc, **({"opi": x["opi"] * sc} if x.get("opi") is not None else {}),
                                   **({"seg": {n: v * sc for n, v in x["seg"].items()}} if x.get("seg") else {})) for x in lst]
                             if e not in have else lst) for e, lst in q.items()}
        val = {e: lst[-1]["rev"] for e, lst in q.items()}            # 나중 공시(재표시) 값
        ok = set()
        for e, lst in q.items():
            if e in have:
                if abs(val[e] / have[e] - 1) <= 0.02:
                    ok.add(e)
            elif len(lst) >= 2 and abs(lst[0]["rev"] / lst[-1]["rev"] - 1) <= 0.005:
                ok.add(e)
        if ann_ok:
            for a in ann.get("points") or []:
                if not (a.get("end") and a.get("rev")):
                    continue
                qs = [d.isoformat() for d in _fy_quarters(a["end"], step)]
                vals = [have.get(e, val.get(e)) for e in qs]
                if all(vals) and abs(sum(vals) / a["rev"] - 1) <= 0.015:
                    ok.update(e for e in qs if e in q)
        add = [{"end": e, "rev": val[e], "opi": q[e][-1].get("opi")} for e in sorted(ok) if e not in have]
        # **외톨이 분기는 안 싣는다**(11/13 TK·IX: 옛 분기 총매출이 띄엄띄엄 들어오자 점 사이 간격이 반년으로 읽혀 분기 회사가 반기로 바뀌고
        # 멀쩡한 칸이 사라졌다). 바로 앞이나 뒤 분기(80~100일)가 우리에게 있거나 같이 들어올 때만.
        if step == 3:
            allp = sorted(set(have) | {x_["end"] for x_ in add})
            add = [x_ for x_ in add if any(75 <= abs((date.fromisoformat(o_) - date.fromisoformat(x_["end"])).days) <= 100 for o_ in allp)]
        if add:
            out[key] = merge_fin(f or None, {"v": 1, "freq": f.get("freq") or "Q", "cur": st.get("cur") or "USD",
                                             "src": "pr", "points": add})
            n_fin += len(add)
            n_co += 1
        segs = {}
        for e in ok:
            x = next((r for r in reversed(q[e]) if r.get("seg")), None)   # 나중 공시 것(지금 기준으로 재표시된 값)
            if x:
                segs[e] = x["seg"]
        if len(segs) >= 2:
            FPI_SEG[key] = segs
    n_cos = load_fpi_co(out, co)
    if n_cos:
        print(f"  외국 기업 사업부(회사 단위로 읽은 것): {n_cos:,}칸 · {len(co):,}곳")
    if n_fin or FPI_SEG:
        print(f"  외국 기업 6-K 보도자료: 옛 분기 총매출 {n_fin:,}칸({n_co:,}곳) · 사업부를 읽은 회사 {len(FPI_SEG):,}")


def load_fpi_co(out, co=None):
    """**회사 단위로 한 번에 읽은 사업부**(ai_fpi_co.py → fpi_co.json, 11/10). 한 이름 체계·한 기준으로 정리된 줄이라 장마다 읽은 것보다 앞선다.
    수집기가 '부문 합 ÷ 총매출이 분기마다 고른가'로 걸렀다. 여기서는 **그 분기 총매출을 우리가 가졌을 때만** 싣는다(pend = 수집기 때는 없던 분기)."""
    if co is None:
        co = json.loads((HERE / "data" / "fpi_co.json").read_text(encoding="utf-8")).get("stocks") or {}
    n_cos = 0
    for key, st in co.items():
        f = out.get(key) or {}
        # fill = 화면에 이미 사업부가 있는 회사의 빈 분기만 메운 것(일본 — ai_jp_co.py). 한 칸이어도 싣는다.
        if (f.get("cur") or "") != (st.get("cur") or "") or len(st.get("q") or {}) < (1 if st.get("fill") else 4):
            continue
        ends = [(date.fromisoformat(x["end"]), x["rev"]) for x in f.get("points") or [] if x.get("end") and x.get("rev")]
        segs = dict(FPI_SEG.get(key) or {})
        for e, x in st["q"].items():
            d = date.fromisoformat(e)
            hit = min(ends, key=lambda t: abs((t[0] - d).days), default=None)
            if not hit or abs((hit[0] - d).days) > 20 or len(x.get("seg") or {}) < 2:
                continue
            if x.get("pend") and abs(x["rev"] / hit[1] - 1) > 0.02:      # 임시 총매출로 검산한 분기 — 나중에 얻은 총매출과 맞아야
                continue
            segs[e] = x["seg"]
            n_cos += 1
            if x.get("uv"):                                          # 검산 안 된 값 — 표시를 달아 싣고, 있는 줄은 안 갈아 끼운다
                FPI_UV.setdefault(key, set()).add(e)
            elif st.get("fill"):
                FPI_FILL.setdefault(key, {})[e] = hit[1]             # 그 분기 총매출 — load_fpi_seg 가 헌 줄과 견줄 때 쓴다
        if len(segs) >= (1 if st.get("fill") else 2):               # fill 은 한 칸이어도(11/11: 한 칸짜리 회사 43칸이 여기서 통째로 빠졌다)
            FPI_SEG[key] = segs
    return n_cos


CN_A_ADDED = {}
HK_LONG_WHY = {}                # 열쇠 -> 옛 기간을 못 채운 까닭(빌드 기록·진단용)
HK_WHOLE = {}                   # 열쇠 -> 한 줄을 통째로 새로 세운 까닭(빌드 기록·진단용)
HK_FY_END = {}                  # 시장:코드 -> 결산 달(동방재부 열두 달 누계의 끝 달) — 동화순 비중을 금액으로 바꿀 때 회계연도를 가른다
HK_ZERO = {}                    # 시장:코드 -> 매출이 0 이라고 공시한 누계의 끝 날
HK_CN_LINE = set()              # 본토 손익으로 세우거나 채운 회사 — 홍콩 F10 누계로 GPM 을 메우거나 지우는 뒤 단계(gp_hk·gp_clean.mixed)가 건너뛴다
HK_SAME_JP = {"hk:06288": "jp:9983"}    # 홍콩 예탁증서 = 도쿄 상장본(패스트리테일링) — 엔 매출이 겹치는 20분기에서 똑같다. 홍콩 쪽엔 연간만 온다
# stockanalysis 가 **위안으로 바꿔 준** 회사. 실제 보고 통화는 이것이다 — 동방재부 누계 ÷ 고시환율이 모든 기간에서 천 단위로 떨어진다.
# 바꾼 환율이 분기마다 들쭉날쭉해(SMIC 3Q26 7.41 · 그 분기 실제 6.74) 분기 비교가 틀렸고, 선전국제는 반기를 반으로 가른 가짜 분기였다.
HK_REAL_CUR = {"hk:00981": "USD", "hk:00152": "HKD"}
# 위안으로 안 내는 회사 가운데 고시환율을 알아낸 뒤(12/24) 처음 이어 붙은 곳 — 이익 정의·다른 통화 누계를 새 규칙으로 본다(아래 was)
HK_NEW_FX = {"hk:00992", "hk:01347", "hk:01876", "hk:00522", "hk:09688", "hk:00551", "hk:01910", "hk:09898", "hk:02391", "hk:01475",
             "hk:09658", "hk:03839", "hk:01003"}
HK_A_FROM = {"hk:02601": "2021"}        # 본토 자료를 이 해 **다음**부터만 쓴다: CPIC 은 새 보험 회계기준으로 2022년부터 매출이 다시 쓰였다(1Q21 1,513억 → 1Q22 791억)


def hk_long_fin(out):
    """홍콩 옛 분기·반기(2017~) — 동방재부 F10 누계(scrape_fin_hk_em.py). 회원님(11/01): "홍콩 회사들이 너무
    엉망 — 분기 회사는 1Q18 부터, 아니면 반기로라도." stockanalysis 는 20기간뿐이라 반기 회사는 2021년부터였다.

    1. **통화** — 동방재부는 모든 숫자를 위안으로 준다. 값 = 회사가 낸 값(천 단위) x **누계가 끝나는 날의 인민은행 고시환율**이다
       (12/24, 끝자리로 풀었다 — data/hk_em_fix.json). 그 환율로 나누면 회사가 낸 숫자가 그대로 나온다(레노버 2018년 4~6월
       11,912,725천 달러). 전에는 ECB 달 평균·달 끝을 썼는데 고시환율과 2%까지 어긋났고, 누계끼리 빼면 그 차이가 커져 떨어졌다.
    2. **주기** — 회사마다 하나로 정한다: stockanalysis 점(가짜 분기는 접은 뒤)이 석 달 값인지 여섯 달 값인지 동방재부와 맞춰 보고 정한다.
       상장 서류의 토막 누계(3·9개월)가 한 해에 섞여 있다고 회사 전체를 분기로 보지 않는다 — 반기 회사면 6·12개월 누계만 쓴다.
       분기 회사의 옛 해가 반기뿐이면 비워 둔다(한 줄에 여섯 달 막대와 석 달 막대를 섞지 않는다).
    3. **검산** — 겹치는 기간 매출이 2% 안에서 80% 넘게 맞으면 없는 기간을 모두 채운다. 최근 값이 다시 쓰여(사업 매각·합병) 그만큼
       안 맞으면 **옛 기간과 맞닿은 칸**(분기 셋·반기 둘)이 1% 안일 때만 그 앞을 붙인다. A+H 회사는 홍콩 F10 이 안 맞거나 매출이 없으면
       본토 손익만으로 같은 검사를 한 번 더 한다. 그 밖에는 안 쓴다.
    4. **대볼 분기가 없는 회사** — 막 상장한 A+H 는 본토 손익이 홍콩 F10 과(따로 온 두 소스) 맞을 때, 연간만 온 회사는 동방재부 연간이
       야후 연간과 맞을 때, 분기가 아예 없는 회사는 동방재부 연간이 야후 연간 실적(forecast.json) 두 해 넘게와 천 단위까지 같을 때만 그
       누계로 한 줄을 세운다.
    5. **연간만 나중에 다시 쓴 해** — 연간 − 옛 상반기는 두 기준이 섞여 틀린다. 겹치는 구간에서는 드물지만(반기 0.5% · 분기 2%) 옛 기간은
       댈 것이 없다. 공시에서 손으로 읽은 사업부 합(data/seg_hand)과 다르면 그 값으로 고치고, 음수가 된 칸은 버린다.
    stockanalysis 에 있는 기간은 그대로 두고 **없는 기간만** 채운다. 영업이익 정의가 다르면 한 줄에서 섞지 않는다."""
    try:
        emf = json.loads((HERE / "data" / "financials_hk_em.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    em = emf.get("stocks", {})
    try:
        fix = json.loads((HERE / "data" / "hk_em_fix.json").read_text(encoding="utf-8"))["rate"]
    except (OSError, ValueError, KeyError) as e:
        print(f"  ! 홍콩 고시환율 표(hk_em_fix.json)를 못 읽음 — 위안으로 안 내는 회사의 옛 기간은 못 채운다: {e!r}")
        fix = {}
    # 본토(A주) 손익계산서(scrape_fin_cn_a.py) — 홍콩 상장이 늦어 홍콩 F10 이 짧은 A+H 회사(CATL·헝루이·싼화 4Q23~)의 옛 해.
    # **홍콩 F10 에 그 해 누계가 하나도 없는 해만** 넣는다(한 해 안에서 IFRS·중국 회계기준 누계를 섞어 빼지 않게).
    # 아래 검사(겹치는 기간 매출이 stockanalysis 와 2% 안 · 80% 이상)를 그대로 거친다(회원님 12/21 "중국 상장 쪽도 체크 중이지?").
    try:
        cna = json.loads((HERE / "data" / "financials_cn_a.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        cna = {}
    # 손으로 공시와 맞춰 본 총매출 칸(뒤에서 _fin_cells 가 덮는다) — 대볼 때도 그 값으로 본다(ASMPT 1Q25·3Q25 는 야후가 사업 매각 전 기준)
    try:
        hand = {k: {a: c["rev"] for a, c in v.items() if (c or {}).get("rev")} for k, v in
                json.loads((HERE / "data" / "fin_cells.json").read_text(encoding="utf-8"))["stocks"].items() if k.startswith("hk:")}
    except (OSError, ValueError, KeyError, AttributeError):
        hand = {}
    CN_A_ADDED.clear()
    HK_LONG_WHY.clear()
    HK_WHOLE.clear()
    HK_CN_LINE.clear()
    # 총매출은 营运收入 다 — 营业额 은 이자·기타 매출을 뺀 값일 때가 있다(12/24 메이투안 3Q18~3Q20 이 14~18% 작게 서 있었다). 둘이 다른 칸
    # 157개 가운데 156개에서 stockanalysis 매출이 营运收入 와 같고, A+H 112개 누계 가운데 109개에서 본토 매출이 营运收入 와 같다.
    ITEMS = ("营运收入", "营业额")
    tot = lambda v: v.get("营运收入") if v.get("营运收入") is not None else v.get("营业额")
    mon = lambda k: (int(k[-10:-6]) - int(k[:4])) * 12 + int(k[-5:-3]) - int(k[5:7]) + 1
    for key, r in em.items():
        full = [k for k in r.get("cum") or {} if mon(k) == 12]
        if full:
            HK_FY_END[key] = int(max(full, key=lambda k: k[-10:])[-5:-3])
        zero = {k[-10:] for k, v in (r.get("cum") or {}).items() if v.get("营运收入") == 0}
        if zero:
            HK_ZERO[key] = zero
    yr = lambda d, y: [k for k in d if k.split("/")[1][:4] == y]
    days = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
    mid_of = lambda xs: sorted(xs)[len(xs) // 2]
    has_rev = lambda v: any(v.get(i) is not None for i in ITEMS)

    def near(e, ends, tol=10):
        b = min(ends, key=lambda x: days(x, e), default=None)
        return b if b and days(b, e) <= tol else None

    # 한 해 안에서 분기 매출이 2.5배 넘게 튀면(2억 위안 넘는 칸) 그 해는 안 쓴다 — 본토 쪽 누계가 기간마다 다른 기준일 때
    # (윌세미 2018: 9개월 누계만 옴니비전 합병 뒤 기준 → 3Q18 이 2Q18 의 4.5배. CATL 2017 상장 전 숫자도 1Q 15억 → 2Q 48억).
    # 진짜로 튄 것은 남긴다(12/24). 셋 가운데 하나면 진짜다:
    #  · 따로 온 소스(홍콩 F10·stockanalysis)도 그 분기가 같다(10% 안) — CMOC 3Q19 원자재 상사 인수, 이퉈 4분기
    #  · 같은 자리가 해마다 튀는 계절 회사(트랜스워프 4분기)
    #  · 튄 뒤 두 분기가 새 수준을 이어 간다(세레스 4Q23 192억 → 266억 → 385억). 다시 쓴 누계에서 옛 누계를 뺀 칸이면 앞 분기 몫까지
    #    한 칸에 몰려 다음 분기보다 1.4배 넘게 높다(윌세미 48억 → 30억 · 26억 = 1.7배).
    def cut_year(key, hk, a):
        """본토 손익에서 기준이 튄 가장 늦은 해('' = 없음) — 그 해와 그 앞은 안 쓴다. 둘째 값 = 진짜로 튄 것까지 다 친 해(전에 안 쓰던 해)."""
        def quarters(cum):
            q = {}
            for k, v in cum.items():
                n, x = mon(k), tot(v)
                p = next((w for w in cum if w[:10] == k[:10] and mon(w) == n - 3), None)
                y = 0 if n == 3 else tot(cum[p]) if p else None
                if k[5:7] == "01" and n in (3, 6, 9, 12) and x is not None and y is not None:
                    q[int(k[-10:-6]) * 4 + n // 3 - 1] = x - y
            return q
        q, h = quarters(a), quarters(hk)
        sp = {int(p["end"][:4]) * 4 + int(p["end"][5:7]) // 3 - 1: p["rev"] for p in (out.get(key) or {}).get("points") or []
              if p.get("end") and p["end"][5:7] in ("03", "06", "09", "12") and p.get("rev")}
        jump, both = {}, {}
        for i, y in q.items():
            if i % 4 and i - 1 in q:
                x = q[i - 1]
                both.setdefault(i % 4, []).append(i)
                if x and y and max(x, y) >= 2e8 and (x <= 0 or y <= 0 or not 0.4 <= y / x <= 2.5):
                    jump.setdefault(i % 4, []).append(i)

        def real(i):
            if any(d.get(i) and abs(d[i] / q[i] - 1) <= 0.1 for d in (h, sp)):
                return True
            nx = (q[i + 1] + q[i + 2]) / 2 if i + 1 in q and i + 2 in q else None
            return bool(nx) and nx > 0 and q[i] > 0 and (q[i] <= 1.4 * nx if q[i] > q[i - 1] else q[i] >= 0.7 * nx)
        return (max((str(i // 4) for n, js in jump.items() for i in js if not (len(js) >= 3 and len(js) >= 0.5 * len(both[n])) and not real(i)),
                    default=""), max((str(i // 4) for js in jump.values() for i in js), default=""))

    def mixed(hk, a):
        """홍콩 F10 의 한 해 안에 두 회계기준이 섞였나 — 1·3분기 누계는 본토 손익과 같은데 반기·연간만 다르면(국제 기준) 빼서 만든
        2·3·4분기가 틀린다(12/24 BYD 4Q18 매출이 20%, 남방항공 16% 모자랐다. 본토 누계끼리 빼면 stockanalysis 와 똑같다)."""
        for y in {k.split("/")[1][:4] for k in hk if k.split("/")[1] >= "2017"}:
            for it in (tot, lambda v: v.get("经营溢利")):
                d = {mon(k): abs(it(hk[k]) - it(a[k])) / abs(a[k]["营业额"]) for k in yr(hk, y)
                     if k in a and it(hk[k]) is not None and it(a[k]) is not None and a[k].get("营业额")}
                q, h = [d[n] for n in (3, 9) if n in d], [d[n] for n in (6, 12) if n in d]
                if q and h and max(q) <= 0.002 and max(h) > 0.005:
                    return True
        return False
    own, acum, fresh = {}, {}, {}                 # 홍콩 F10 만(본토 해를 보태기 전) · 본토 누계만(기준이 튄 해는 뺀 것) · 이번에 새로 쓰는 본토 해의 끝
    for key, ra in cna.items():
        if not ra.get("cum"):
            continue
        rec = em.setdefault(key, {})
        cum = dict(rec.get("cum") or {})
        for k, v in cum.items():                  # 드물게 营运收入 쪽이 틀렸다(다탕발전 1H19 378억 · 본토 보고서와 营业额 는 450억)
            t, o, w = v.get("营业额"), v.get("营运收入"), (ra["cum"].get(k) or {}).get("营业额")
            if t and o and w and abs(t / w - 1) <= 0.005 < abs(o / w - 1):
                cum[k] = dict(v, 营运收入=t)
        if cum:
            em[key] = rec = dict(rec, cum=cum)
        own[key] = cum = dict(cum)
        cum = dict(cum)
        ys_a = sorted({k.split("/")[1][:4] for k in ra["cum"]})
        cut, fresh[key] = cut_year(key, cum, ra["cum"])
        cut = max(cut, HK_A_FROM.get(key, ""))    # 튄 해와 그 앞 해들은 기준이 다를 수 있어 통째로 안 쓴다
        acum[key] = {k: v for k, v in ra["cum"].items() if k.split("/")[1][:4] > cut}
        if cum and not any(mon(k) in (3, 9) for k in cum):
            continue                              # 홍콩에선 반기만 내는 회사(본토는 분기) — 안 섞는다. 아래에서 본토 분기로 통째로 세운다
        add = {}
        for y in ys_a:
            if y <= cut:
                continue
            # 홍콩 F10 이 그 해를 빠짐없이(누계 넷, 반기 회사면 둘) 가졌으면 그대로. 모자라면 그 해를 통째로 본토 값으로.
            if sum(has_rev(cum[k]) for k in yr(cum, y)) >= sum(has_rev(ra["cum"][k]) for k in yr(ra["cum"], y)):
                continue
            for k in yr(cum, y):
                cum.pop(k)
            add.update({k: ra["cum"][k] for k in yr(ra["cum"], y)})
        if add:
            cum.update(add)
            em[key] = dict(rec, cum=cum)
            CN_A_ADDED[key] = sorted(k.split("/")[1] for k in add)

    learned = {}                                  # (통화, 달) -> 환율. 표에 없는 새 달은 겹치는 회사들의 비율에서 구한다

    def rate(cur, en):
        if cur == "CNY":
            return 1.0
        return (fix.get(cur) or {}).get(en[:7]) or learned.get((cur, en[:7]))

    def whole_k(x, r):
        """위안 값 ÷ 환율이 천 단위에 떨어지나 -> (그 정수, 떨어졌나)."""
        v = x / r
        k = round(v / 1e3) * 1e3
        return k, abs(v - k) <= 2 + abs(v) * 1e-12

    def orig(x, r):
        """위안 값 -> 회사가 낸 값. 천 단위에 떨어지면 그 정수로 — 환율 반올림 찌꺼기를 남기지 않는다."""
        k, ok = whole_k(x, r)
        return k if r != 1.0 and ok else x / r

    COST = ("销售及分销费用", "研发费用")

    def periods(cum, cur, item):
        """누계 {"시작/끝": {항목: 위안}} -> {끝: {달수: {end, rev, opi, opc, gp, ni}}} (환율을 누계마다 걸고 나서 뺀다).
        3 = 분기, 6 = 회계연도 앞·뒤 반기(4~9월 토막은 아니다), 9·12 = 누계 그대로(잘못 앉은 칸을 알아보는 데만 쓴다).
        cost = 그 기간을 만든 누계들에 판매비·연구개발비 칸이 있었나 — 두 누계의 비용 칸 짜임이 다르면 본업 영업이익을 못 믿는다."""
        by = {}
        # 총매출 칸이 없는 누계가 낀 해(본토 해를 보탠 해)는 그 해를 통째로 营业额 로 — 한 해 안에서 두 항목을 섞어 빼지 않는다
        lack = {k[:10] for k, v in cum.items() if v.get("营运收入") is None and v.get("营业额") is not None} if item == "营运收入" else ()
        for k, v in cum.items():
            st, en = k.split("/")
            n, r = mon(k), rate(cur, en)
            rev = v.get("营业额" if st in lack else item)
            if rev is None and v.get("营运收入") == 0:
                rev = 0.0                         # 매출이 없던 누계(신약 개발 회사의 첫해 상반기) — 0 으로 두어야 그 뒤 반기를 뺄 수 있다
            if n not in (3, 6, 9, 12) or not r or rev is None:
                continue
            # opc: 본업 영업이익(毛利 − 판매비 − 관리비 − 연구개발비 − 본토 보고서의 税金及附加). 经营溢利 에는 투자 처분익·공정가치 평가익이 섞인다
            # (우시앱텍 4Q25 70% · 2Q18 46% — 회원님 12/17 "OPM 맞아?"). 아래에서 stockanalysis 영업이익과 더 잘 맞는 쪽을 쓴다.
            opc = v["毛利"] - (v.get("税金") or 0) - v["行政开支"] - (v.get("销售及分销费用") or 0) - (v.get("研发费用") or 0) \
                if v.get("毛利") is not None and v.get("行政开支") is not None else None
            by.setdefault(st, {})[n] = (en, {a: None if x is None else orig(x, r) for a, x in (
                ("rev", rev), ("gp", v.get("毛利")), ("opi", v.get("经营溢利")), ("opc", opc), ("ni", v.get("股东应占溢利")))},
                tuple(v.get(c) is not None for c in COST))
        got = {}
        for g in by.values():
            for n, (en, v, cs) in g.items():
                for p in (0, 3, 6, 9):
                    if p >= n or (p and p not in g) or (n, p) == (9, 3) or en < "2017-01-01":
                        continue
                    w = v if not p else {a: (v[a] - g[p][1][a]) if v[a] is not None and g[p][1][a] is not None else None for a in v}
                    if w["rev"]:
                        e = date.fromisoformat(en)
                        got.setdefault(en, {}).setdefault(n - p, dict(
                            w, end=en, mid=(e - timedelta(days=45 if n - p == 3 else 85)).isoformat(),
                            cost=cs if not p or cs == g[p][2] else None, use=(en,) if not p else (en, g[p][0]),
                            base0=g[p][0] if p and g[p][1]["rev"] == 0 else None))
        return got

    # 표에 없는 새 달(다음 분기부터) — 그 달에 끝난 누계 ÷ stockanalysis 의 같은 기간 합. 다섯 곳 넘게, 60% 넘게 0.05% 안에 모일 때만 쓴다.
    miss = {}
    for key, rec in em.items():
        sa = out.get(key) or {}
        cur = sa.get("cur") or ""
        if cur in ("", "CNY") or sa.get("freq") not in ("Q", "H"):
            continue
        new = [k for k in rec.get("cum") or {} if not rate(cur, k[-10:]) and mon(k) in (3, 6, 9, 12) and tot(rec["cum"][k])]
        if not new:
            continue
        sp = {p["end"]: p["rev"] for p in fold_fake_quarters(dedup_points(sa["points"])) if p.get("end") and p.get("rev")}
        for k in new:
            st, en = k.split("/")
            for step in (3, 6):                   # 누계를 빈틈없이 덮는 점들의 합
                es = [near((date.fromisoformat(en) - timedelta(days=round(30.44 * step * i))).isoformat(), sp) for i in range(mon(k) // step)]
                if es and all(es) and len(set(es)) == len(es) and min(es) > st:
                    miss.setdefault((cur, en[:7]), []).append(tot(rec["cum"][k]) / sum(sp[e] for e in es))
                    break
    for ck, rs in miss.items():
        m_ = mid_of(rs)
        if len(rs) >= 5 and sum(abs(r / m_ - 1) <= 5e-4 for r in rs) >= 0.6 * len(rs):
            learned[ck] = m_
    if learned:
        print("  홍콩 고시환율 표에 없는 달 — 겹치는 회사 비율로 구함: " + " ".join(f"{c} {m_} {r:.5g}" for (c, m_), r in sorted(learned.items())))

    def fit(cum, cur, base, folded, raw=()):
        """겹치는 기간 매출로 주기(석 달·여섯 달)·매출 항목·붙이는 방식을 정한다. 못 붙이면 까닭(글자)."""
        sp = {p["end"]: p for p in base if p.get("end") and p.get("rev")}
        recent = set(sorted(sp)[-6:])
        cand = {}                                 # stockanalysis 의 최근 점들이 석 달 값과 맞나, 여섯 달 값과 맞나
        for item in ITEMS:
            got = periods(cum, cur, item)
            for step in (3, 6):
                prs = [(got[e][step], sp[near(e, sp)]) for e in sorted(got) if step in got[e] and near(e, sp)]
                er = [abs(p["rev"] / q["rev"] - 1) for p, q in prs]
                share = sum(x <= 0.02 for x in er) / len(er) if er else 0
                # 두 매출 항목이 다 맞으면 더 긴 쪽(본토 해를 보탠 회사는 '营运收入' 칸이 그 해에 없다)
                sc = (sum(x <= 0.01 for x, (p, q) in zip(er, prs) if q["end"] in recent), share >= 0.8,
                      sum(step in g for g in got.values()), share, -mid_of(er) if er else 0)
                if step not in cand or sc > cand[step][0]:
                    cand[step] = (sc, got, prs, er)
        step = 6 if folded or half_yearly(base) else 3
        if not folded and cand[3][0][0] != cand[6][0][0]:
            step = 3 if cand[3][0][0] > cand[6][0][0] else 6
        _, got, prs, er = cand[step]
        # 잘못 앉은 칸 — 길이가 다른 값이 한 칸에 들어온 것: 첫 칸이 연간 값인 상장 초기 회사, 반기 줄에 앉은 석 달 값(FS 2H25 791 = 4분기만,
        # 여섯 달은 1,566). 짝에서 빼고 화면에서도 뺀다.
        wrong = set()
        for e, q in sp.items():
            g = got.get(near(e, got) or "") or {}
            if step in g and abs(g[step]["rev"] / q["rev"] - 1) <= 0.02:
                continue
            # 같은 해의 짧은 누계에 매출 칸이 아예 없으면(그때까지 매출 0) 연간 값이 곧 하반기 값이다 — 잘못 앉은 것이 아니다
            none_yet = any(k.split("/")[1] < e and days(k.split("/")[1], e) < 300 and k[:10] > "%d%s" % (int(e[:4]) - 1, e[4:]) and
                           not any(v.get(i) for i in ITEMS) for k, v in cum.items())
            if any(n != step and abs(w["rev"] / q["rev"] - 1) <= 1e-3 for n, w in g.items()) and not none_yet:
                wrong.add(e)
        # 접으면서 버린 짝 없는 분기(FS 4Q24·4Q25)가 동방재부의 석 달 값과 천 단위까지 같은 것도 같은 증거다
        lone = [(p, got.get(near(p["end"], got) or "") or {}) for p in raw if folded and p.get("end") and p.get("rev") and not near(p["end"], sp, 100)]
        same = len(wrong) + sum(3 in g and abs(g[3]["rev"] / p["rev"] - 1) <= 1e-4 for p, g in lone)
        if not prs and same < 2:                  # 둘 넘게 천 단위까지 같으면(길이만 다르다) 같은 숫자를 쓰는 소스다
            return "매출 항목 없음" if not any(v.get(i) for v in cum.values() for i in ITEMS) else "환율 없음" if not got else "겹치는 기간 없음"
        er = [x for x, t in zip(er, prs) if t[1]["end"] not in wrong]
        prs = [t for t in prs if t[1]["end"] not in wrong]
        k = 3 if step == 3 else 2
        if (prs and (max(er) <= 1e-4 or (len(prs) >= 2 and sum(x <= 0.02 for x in er) >= 0.8 * len(er)))) or (not prs and same >= 2):
            mode = "맞음"                          # 하나뿐이어도 천 단위까지 똑같으면 우연이 아니다
        elif len(prs) >= 3 and all(x <= 0.005 for x in er[-2:]) and \
                all(0.85 <= p["rev"] / q["rev"] < 1 for (p, q), x in zip(prs, er) if x > 0.02):
            # 회사가 매각 사업을 빼고 최근 분기를 다시 써서(우시앱텍 2025 — 동방재부는 다시 쓴 값, 야후는 처음 값) 맞는 칸이 80% 밑이면:
            # 가장 최근 두 칸이 0.5% 안에서 맞고 안 맞는 칸이 모두 동방재부 쪽이 85~100%(뺀 만큼 작다)일 때만 받아들인다.
            mode = "다시 쓴 기준"
        elif len(er) >= k and all(x <= 0.01 for x in er[:k]):
            mode = "경계"
        else:
            return "매출이 안 맞음"
        return {"step": step, "got": got, "prs": prs, "er": er, "wrong": wrong, "mode": mode}

    def closer(prs, keys=("opc", "opi"), ref="opi"):
        """이익 정의 고르기 — 겹치는 기간의 이익률이 상대 쪽(ref)에 가장 가까운 것 -> (이름, 같은 정의인가, 이익률 차이, 이어도 되나).
        이익률끼리 견주므로 통화가 달라도 된다. 차이 = 칸마다의 차이를 10%p 에서 자른 평균(한 칸만 크게 튀는 정의보다 고르게 가까운 정의를).
        같은 정의 = 열에 여덟 칸이 5% 안(비율) 또는 1%p 안 · 또는 절반 넘게 1%p 안 · 또는 옛 칸과 맞닿은 세 칸이 1%p 안.
        이어도 되나 = 차이 가운뎃값이 3%p 안이고, 크게(10%p · 2할 넘게) 다른 칸이 열에 하나도 안 된다(일회성 손익이 섞인 정의가 아니다)."""
        best = (keys[0], False, None, False)
        for k in keys:
            d = [(p[k] / p["rev"], q[ref] / q["rev"]) for p, q in prs if p.get(k) is not None and q.get(ref) and q.get("rev")]
            if d:
                e = [abs(x - y) for x, y in d]
                g, m_ = sum(min(x, 0.1) for x in e) / len(e), mid_of(e)
                same = sum(x <= 0.01 or abs(a / b - 1) <= 0.05 for x, (a, b) in zip(e, d)) >= 0.8 * len(d) or \
                    (len(d) >= 3 and (m_ <= 0.01 or max(e[:3]) <= 0.01))
                near_ = m_ <= 0.03 and sum(x > 0.1 and abs(a / b - 1) > 0.2 for x, (a, b) in zip(e, d)) < 0.1 * len(d)
                if best[2] is None or (same, -g) > (best[1], -best[2]):
                    best = (k, same, g, near_)
        return best

    def trust(pts, seen=None):
        """본업 영업이익을 못 믿을 칸은 비운다 — 빼는 두 누계의 비용 칸 짜임이 다르거나, 요즘은 따로 내는 연구개발비 칸이 옛 기간에만 비었을 때.
        홍콩 F10 에만 쓴다 — 본토 손익계산서는 연구개발비 칸이 없던 때(~2018) 관리비가 그것을 품고 있어 빼는 합이 같다."""
        rd = [p for p in (seen or pts)[-6:] if p.get("cost")]
        rd = bool(rd) and sum(p["cost"][1] for p in rd) >= 0.8 * len(rd)
        return [dict(p, opc=None) if p.get("opc") is not None and (p["cost"] is None or (rd and not p["cost"][1])) else p for p in pts]

    def points(pts, k, step):
        lab = h_label if step == 6 else q_label
        return [dict({a: p.get(a) for a in ("rev", "gp", "ni", "end", "mid")}, opi=p.get(k), label=lab(p["end"], p["mid"])) for p in pts]

    def cadence(cum):
        """요즘(가장 최근 두 회계연도) 분기를 다 내나, 반기만 내나."""
        g = {}
        for k in cum:
            g.setdefault(k[:10], set()).add(mon(k))
        full = [g[s] for s in sorted(g) if 12 in g[s]][-2:]
        return 3 if full and all({3, 6, 9, 12} <= x for x in full) else 6

    def whole(key, sa, cum, cur, item, step, k, why):
        """대볼 분기가 없거나 바꿔 세워야 하는 회사 — 한 소스의 누계로 한 줄을 통째로."""
        got = periods(cum, cur, item)
        pts = [got[e][step] for e in sorted(got) if step in got[e]]
        pts = pts if key in HK_CN_LINE else trust(pts)
        if item == "毛利":
            pts = [dict(p, gp=None) for p in pts]
        if len(pts) < 2:
            return False
        HK_SHORT[key] = dict(sa)                         # '정체·적자' 규칙은 잇기 전 점으로(hk_weak)
        out[key] = dict(sa, freq="Q" if step == 3 else "H", cur=cur, points=points(pts, k, step), src="em")
        HK_WHOLE[key] = why
        return True

    # --- 대볼 분기가 없거나 바꿔 세울 회사 먼저
    for key in list(em):
        sa, cum = out.get(key) or {}, em[key].get("cum") or {}
        have = sa.get("points") if sa.get("freq") in ("Q", "H") else None
        cur = sa.get("cur") or "CNY"
        if key in HK_SAME_JP and not have and (out.get(HK_SAME_JP[key]) or {}).get("points"):
            jp, HK_SHORT[key] = out[HK_SAME_JP[key]], dict(sa)
            out[key] = dict(sa, **{a: b for a, b in jp.items() if a in ("freq", "cur", "src")}, points=[dict(p) for p in jp["points"]])
            HK_WHOLE[key] = "도쿄 상장본"
        elif key in HK_REAL_CUR and have:
            c, hk = HK_REAL_CUR[key], own.get(key, cum)
            # 천 단위에 떨어지는 누계만 — 선전국제의 9개월 누계는 자회사(선전고속도로)가 위안으로 낸 숫자다
            fits = {k: v for k, v in hk.items() if rate(c, k[-10:]) and all(whole_k(x, rate(c, k[-10:]))[1] for x in v.values() if x)}
            if len(fits) < 0.85 * len(hk) or days(max(k[-10:] for k in fits), max(p["end"] for p in have if p.get("end"))) > 100:
                print(f"  ! {key} 이제 {c} 로 안 내는 듯 — HK_REAL_CUR 를 다시 볼 것(천 단위에 떨어지는 누계 {len(fits)}/{len(hk)})")
                continue
            hk, step = fits, cadence(fits)
            got = periods(hk, c, "营运收入")
            base = fold_fake_quarters(dedup_points(have))
            ends = [p["end"] for p in base if p.get("rev") and p.get("opi")]
            k = closer([(got[e][step], next(p for p in base if p["end"] == near(e, ends))) for e in got if step in got[e] and near(e, ends)])[0]
            whole(key, {a: b for a, b in sa.items() if a != "eps"}, hk, c, "营运收入", step, k, "실제 보고 통화")
        elif key in acum and acum[key] and cur == "CNY" and \
                (not have or (own[key] and not any(mon(k) in (3, 9) for k in own[key]) and half_yearly(dedup_points(have)))):
            # A+H — 본토 손익(따로 온 소스)이 홍콩 F10 과 같은 기간에서 맞을 때 본토 분기로 통째로 세운다(회원님 — A+H 는 분기로).
            # 대볼 점이 없으면 2% 안 80% 이상(네 기간 넘게) + 야후 연간이 있으면 그것과도 2% 안. 반기 화면을 바꿀 때는 1% 안이어야 하고 최근 둘은 꼭.
            a, tol = acum[key], 0.01 if have else 0.02
            both = sorted((k for k in own[key] if k in a and tot(own[key][k]) and a[k].get("营业额")), key=lambda k: k[-10:])
            hit = [abs(tot(own[key][k]) / a[k]["营业额"] - 1) <= tol for k in both]
            year = {k[-10:]: v["营业额"] for k, v in a.items() if mon(k) == 12 and v.get("营业额")}
            ann = [abs(year[near(p["end"], year)] / p["rev"] - 1) <= 0.02 for p in (sa.get("points") or []) if not have and p.get("rev") and near(p["end"], year)]
            # 매출 정의만 다른 회사(징허집적 02249 · 딩타이 01377 — 홍콩 쪽은 기타 매출을 뺀 값이라 1~7% 작다): 귀속 순이익이 모든 기간(넷 넘게)
            # 0.1% 안으로 똑같으면 같은 회사 같은 기간이다. 본토 보고서 매출로 세운다(홍콩 3·9개월 칸은 본토 값이라 홍콩끼리는 못 뺀다).
            ni = [(own[key][k].get("股东应占溢利"), a[k].get("股东应占溢利")) for k in both]
            twin = not have and len(ni) >= 4 and all(x and y and abs(x / y - 1) <= 1e-3 for x, y in ni) and \
                all(abs(tot(own[key][k]) / a[k]["营业额"] - 1) <= 0.1 for k in both)
            if (len(hit) >= (3 if have else 4) and sum(hit) >= 0.8 * len(hit) and all(hit[-2:]) or twin) and all(ann):
                HK_CN_LINE.add(key)
                whole(key, sa, a, "CNY", "营业额", 3, "opc" if any(v.get("毛利") for v in a.values()) else "opi",
                      "본토 분기로 바꿈" if have else "본토 손익(대볼 점 없음)")
            elif not have:
                HK_LONG_WHY[key] = "본토·홍콩 매출이 다름"
        elif not have and sa.get("points") and cum:
            # 연간만 온 회사(허치메드·페레티) — 동방재부 연간 누계가 야후 연매출과 모두 1% 안(두 해 넘게)인 항목을 매출로
            ys = {k[-10:]: v for k, v in cum.items() if mon(k) == 12 and rate(cur, k[-10:])}
            for item in ITEMS + ("毛利",):
                prs = [(ys[near(p["end"], ys)].get(item), p) for p in sa["points"] if p.get("rev") and near(p["end"], ys)]
                if len(prs) >= 2 and all(x and abs(x / rate(cur, near(p["end"], ys)) / p["rev"] - 1) <= 0.01 for x, p in prs):
                    got = periods(cum, cur, item)
                    k = closer([(got[near(p["end"], ys)][12], p) for _, p in prs if 12 in (got.get(near(p["end"], ys)) or {})])[0]
                    whole(key, sa, cum, cur, item, cadence(cum), k, "야후 연간으로 검산")
                    break

    # --- stockanalysis 분기·반기가 있는 회사 — 없는 기간만 채운다
    def foreign(k, v, cur):
        """이 누계를 낸 통화가 지금 줄의 통화와 다른가 — 다른 통화의 고시환율로만 모든 값이 천 단위에 떨어지면(화룬가스는 2023년 상반기까지
        홍콩 달러, 지금은 위안). 그런 기간은 새로 붙이지 않는다(통화를 환산하지 않는다)."""
        xs = [x for x in v.values() if x]
        whole_in = lambda c: bool(rate(c, k[-10:])) and all(whole_k(x, rate(c, k[-10:]))[1] for x in xs)
        return len(xs) >= 3 and not whole_in(cur) and any(whole_in(c) for c in ("HKD", "USD", "CNY") if c != cur)

    def hand_rev(key, cur, step, base):
        """공시에서 손으로 읽은 사업부 합(data/seg_hand/hk_*.json) -> {끝날: 총매출}. 지금 화면 칸과 열에 여덟 넘게 1% 안일 때만(네 칸 넘게)."""
        try:
            d = json.loads((HERE / "data" / "seg_hand" / (key.replace(":", "_") + ".json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if (d.get("cur") or cur) != cur or d.get("unit") not in (None, "million"):
            return {}
        h = {r["end"]: 1e6 * sum(x for x in (r.get("v") or {}).values() if x) for r in ((d.get("seg") or {}).get("periods") or [])
             if r.get("months") == step and r.get("end")}
        sp = {p["end"]: p["rev"] for p in base if p.get("end") and p.get("rev")}
        ok = [abs(h[e] / sp[near(e, sp)] - 1) <= 0.01 for e in h if near(e, sp)]
        return {e: x for e, x in h.items() if x} if len(ok) >= 4 and sum(ok) >= 0.8 * len(ok) else {}

    n_used, core, edge, cn_only, rst, moved, byhand = {}, 0, [], [], [], {}, []
    for key, rec in em.items():
        sa, cum = out.get(key), rec.get("cum")
        if key in HK_WHOLE or not sa or not sa.get("points") or not cum or sa.get("freq") not in ("Q", "H"):
            continue
        cur = sa.get("cur") or ""
        raw = dedup_points(sa["points"])
        hc = hand.get(key) if key in HK_NEW_FX else None
        if hc:
            raw = [dict(p, rev=hc[q_label(p["end"])]) if p.get("end") and p.get("rev") and q_label(p["end"]) in hc else p for p in raw]
        base = fold_fake_quarters(raw)
        folded = len(base) < len(raw)
        if not any(p.get("end") and p.get("rev") for p in base):
            continue
        f = fit(cum, cur, base, folded, raw)
        # was: 전부터 이어 붙던 회사(접지 않은 원래 점과 그대로 견줘도 매출이 맞는 곳) — 화면에 있던 영업이익을 비우지 않는다.
        # plain: 그 가운데 주기도 그대로인 곳 — 화면 값이 안 바뀌게 영업이익·GPM 을 하던 대로 고른다. cn: 본토 손익만으로 채우나.
        was = isinstance(f, dict) and f["mode"] != "경계" and key not in HK_NEW_FX and any(map(has_rev, own.get(key, cum).values()))
        plain = cn = False
        if was:
            sp0 = {p["end"]: p["rev"] for p in raw if p.get("end") and p.get("rev")}
            n0 = 3 if any(mon(k) in (3, 9) and v.get("营业额") is not None for k, v in cum.items()) else 6
            e0 = [abs(g[n0]["rev"] / sp0[near(e, sp0)] - 1) <= 0.02 for e, g in f["got"].items() if n0 in g and near(e, sp0)]
            was = (len(sp0) < 3 or half_yearly(raw) == (n0 == 6)) and \
                (f["mode"] == "다시 쓴 기준" or (len(e0) >= 2 and sum(e0) >= 0.8 * len(e0))) and \
                any(n0 in g and g[n0]["base0"] is None and not near(e, sp0) for e, g in f["got"].items())      # 채울 칸이 있었나
            plain = was and f["step"] == n0
        if acum.get(key) and cur == "CNY" and not (isinstance(f, dict) and f["mode"] == "다시 쓴 기준"):
            # A+H — 홍콩 F10 이 안 맞거나, 본토 손익이 stockanalysis 와 더 똑같거나, 홍콩 F10 에 두 회계기준이 섞였으면 본토 손익만으로.
            # stockanalysis 점의 80% 넘게를 덮고 '맞음'이어야 한다.
            g = fit(acum[key], cur, base, folded)
            tight = lambda h: sum(x <= 1e-3 for x in h["er"]) / max(1, len(h["er"]))
            cn = isinstance(g, dict) and g["mode"] == "맞음" and len(g["prs"]) >= max(3, 0.8 * sum(1 for p in base if p.get("rev"))) and \
                (isinstance(f, str) or f["mode"] == "경계" or tight(g) >= tight(f) + 0.1 or mixed(own[key], cna[key]["cum"]))
            if cn:
                hk = f["got"] if isinstance(f, dict) else periods(cum, cur, "营运收入")
                if isinstance(f, dict) and f["mode"] == "맞음":    # 본토에서 잘린 해는 홍콩 F10 값 그대로 둔다
                    ys = {e[:4] for e in g["got"]}
                    g["got"] = dict({e: v for e, v in hk.items() if e[:4] not in ys}, **g["got"])
                f, plain = g, False
                cn_only.append(key)
                HK_CN_LINE.add(key)
            elif isinstance(f, str) and isinstance(g, str):
                f = "본토 매출과도 다름"
                # 따로 온 두 소스(본토 보고서·홍콩 F10)가 모든 기간에서 같은데(1% 안 · 네 기간 넘게) 야후 분기만 한 칸도 안 맞으면 야후가 틀린 것이다
                # (에스턴 02715 1Q25 매출: 야후 997 · 두 보고서 1,244백만 위안) — 본토 분기로 통째로 세운다.
                a, h = acum[key], own[key]
                two = [abs(tot(h[k]) / a[k]["营业额"] - 1) for k in h if k in a and tot(h[k]) and a[k].get("营业额")]
                aq = {e: x[3]["rev"] for e, x in periods(a, cur, "营业额").items() if 3 in x}
                off = [abs(p["rev"] / aq[near(p["end"], aq)] - 1) for p in base if p.get("end") and p.get("rev") and near(p["end"], aq)]
                if len(two) >= 4 and max(two) <= 0.01 and len(off) >= 3 and min(off) > 0.02:
                    HK_CN_LINE.add(key)
                    if whole(key, sa, a, "CNY", "营业额", 3, "opc" if any(v.get("毛利") for v in a.values()) else "opi", "본토 손익(야후 분기가 틀림)"):
                        continue
        if isinstance(f, str):
            HK_LONG_WHY[key] = f
            continue
        step, got, prs, er, wrong, mode = (f[a] for a in ("step", "got", "prs", "er", "wrong", "mode"))
        if plain and key in CN_A_ADDED:
            # 전에는 튀었다고 안 쓰던 본토 해 — 홍콩 F10 끼리 빼서 나오는 칸은 그 값 그대로 둔다(이노케어 2021: 1·2분기만 본토, 3·4분기는 전부터 홍콩 값)
            hk = periods(own[key], cur, "营运收入")
            for e in got:
                w = (hk.get(e) or {}).get(step) if e[:4] <= fresh[key] else None
                if w and step in got[e] and abs(w["rev"] / got[e][step]["rev"] - 1) <= 0.002:
                    got[e][step] = w
        good = [t for t, x in zip(prs, er) if x <= 0.02]
        pts = [got[e][step] for e in sorted(got) if step in got[e]]
        gk = "gp"
        if plain:
            # 영업이익 정의 — 본업(opc)이 stockanalysis 와 맞고 모든 기간에 있으면 본업, 아니면 经营溢利(12/17). 经营溢利 가 stockanalysis 와
            # 안 맞으면 겹치는 칸도 고른 것으로 맞춘다(한 줄 한 정의).
            def agree(k):
                ok = [abs(p[k] / q["opi"] - 1) <= 0.05 for p, q in (good if mode != "맞음" else prs) if p.get(k) and q.get("opi")]
                return bool(ok) and sum(ok) / len(ok) >= 0.8
            # (매출 0 인 누계를 뺀 칸은 毛利 칸이 없어 본업을 못 셈한다 — 그 칸 하나 때문에 줄 전체의 정의가 바뀌지 않게 여기서는 안 본다)
            k = "opc" if all(p.get("opc") is not None for p in pts if p.get("opi") is not None and p["base0"] is None) and agree("opc") else "opi"
            same, blank = agree("opi"), False
        else:
            # 새로 붙는 회사 — 이익률이 stockanalysis 와 가장 가까운 정의. 3%p 넘게 벌어지면 옛 칸을 비운다(정의가 다른 값을 이어 붙이지 않는다).
            if cn:                                # 본토 정의가 멀면 홍콩 F10 의 이익을 본다(매출은 본토 그대로)
                h = {p["end"]: p for p in trust([hk[e][step] for e in sorted(hk) if step in hk[e]])}
                for i, p in enumerate(pts):
                    w = h.get(near(p["end"], h) or "")
                    pts[i] = dict(p, opc2=w["opc"], opi2=w["opi"], gp2=w["gp"] / w["rev"] * p["rev"] if w["gp"] is not None else None) if w else p
                by = {p["end"]: p for p in pts}
                good = [(by[p["end"]], q) for p, q in good]
            else:
                pts = trust(pts, [p for p, _ in prs])
            k, same, gap, ok = closer(good)
            gk, g_same, gg, g_ok = closer(good, ("gp",), "gp")
            if cn:
                full = [a for a in ("opc2", "opi2") if sum(p.get(a) is not None for p in pts) >= 0.9 * sum(p.get(k) is not None for p in pts)]
                k2, same2, gap2, ok2 = closer(good, full) if full else (k, False, None, False)
                if gap2 is not None and not same and (gap is None or same2 or gap2 < gap - 0.003):
                    k, same, gap, ok = k2, same2, gap2, ok2
                _, g_same2, gg2, g_ok2 = closer(good, ("gp2",), "gp")
                if gg2 is not None and (gg is None or gg2 < gg - 0.003):
                    gk, g_same, gg, g_ok = "gp2", g_same2, gg2, g_ok2
            same = same or (was and len(good) < 3)            # 막 상장해 겹치는 칸이 둘뿐 — 정의를 못 가린다. 빈칸만 채우고 있던 칸은 그대로
            blank = not same and not was and (mode == "경계" or not ok)
            if gap is None and mode != "경계" and not any(q.get("opi") is not None for q in base):
                # stockanalysis 에 영업이익이 아예 없는 회사 — 섞일 것이 없으니 한 줄을 모두 이 소스로
                k, blank = "opc" if sum(p.get("opc") is not None for p in pts) >= 0.8 * len(pts) else "opi", False
            if gg is not None and not g_same and not g_ok:
                gk = None
        core += k in ("opc", "opc2")
        pts = points([dict(p, gp=p.get(gk) if gk else None) for p in pts], k, step)
        have = [p["end"] for p in base if p.get("end") and p.get("rev") and p["end"] not in wrong]
        add = [dict(p, opi=None) if blank else p for p in pts if not near(p["end"], have)]
        if not plain:
            alien = {k_[-10:] for k_, v in cum.items() if foreign(k_, v, cur)}
            out_ = {p["end"] for p in add} & {e for e, g in got.items() if step in g and alien & set(g[step]["use"])}
            if out_:
                add = [p for p in add if p["end"] not in out_]
                moved[key] = len(out_)
        if not was and prs:                       # 맞닿은 칸이 맞는(2% 안) 곳에서만 — 맨 앞 겹침보다 앞, 그리고 앞뒤 이웃이 다 맞는 빈칸
            off = {t[0]["end"]: x for t, x in zip(prs, er)}
            es = sorted(off)

            def open_(e):
                b, a = [x for x in es if x < e], [x for x in es if x > e]
                lim = 0.01 if mode == "경계" else 0.02
                return (not b or off[b[-1]] <= lim) and (not a or off[a[0]] <= lim) and (a or (len(b) > 1 and off[b[-2]] <= lim))
            add = [p for p in add if open_(p["end"]) and (not hc or abs(p["rev"] / hc.get(p["label"], p["rev"]) - 1) <= 0.02)]
        if not any(p["rev"] < 0 for p in base if p.get("rev")):
            add = [p for p in add if p["rev"] > 0]          # 연간만 다시 써서 빼면 음수가 되는 칸(BC테크놀로지 2H21)
        # 연간만 나중에 다시 쓴 해는 빼서 만든 칸이 틀린다(시노바이오팜 2H22: 다시 쓴 연간 260억 − 옛 상반기 152억 = 108억, 공시는 136억) —
        # 공시에서 손으로 읽은 사업부 합이 있으면 매출을 그것으로 고치고, 기준이 섞인 이익은 비운다. 새로 붙는 회사는 비어 있던 칸도 그것으로 채운다.
        ht = hand_rev(key, cur, step, base) if mode != "다시 쓴 기준" else {}
        for e in sorted(ht):
            i = next((i for i, p in enumerate(add) if days(p["end"], e) <= 10), None)
            if (i is None and not was and not any(p.get("end") and days(p["end"], e) <= 10 for p in base)) or \
                    (i is not None and abs(ht[e] / add[i]["rev"] - 1) > 0.03):
                p = {"end": e, "rev": ht[e], "opi": None, "gp": None, "ni": None, "label": (h_label if step == 6 else q_label)(e)}
                add = [x for j, x in enumerate(add) if j != i] + [p]
                byhand.append(f"{key} {p['label']}")
        if not add and not wrong and not folded:
            continue
        base = [dict(p, label=h_label(p["end"])) if folded else p for p in base if p.get("end") not in wrong]
        ep = {p["end"]: p for p in pts}
        for i, q in enumerate(base):
            e = q.get("end") and near(q["end"], ep)
            if not e:
                continue
            p = ep[e]
            # GPM(12/21): stockanalysis 칸에 매출총이익이 없으면 같은 기간 동방재부 GP÷매출(위안끼리)로
            if q.get("gp") is None and q.get("gpr") is None and p.get("gp") is not None:
                q = dict(q, gpr=p["gp"] / p["rev"])
            if mode == "다시 쓴 기준":
                # 다시 쓴 기준으로 한 줄을 맞춘다 — 야후의 처음 값(매각 사업 포함)을 동방재부의 다시 쓴 값으로 바꾼다(전년비가 안 부풀게).
                q = dict(q, rev=p["rev"], opi=p.get("opi"), ni=p.get("ni"))
            elif not blank and p.get("opi") is not None and (not same or q.get("opi") is None) and \
                    abs(p["rev"] / ((hand.get(key) or {}).get(p["label"]) or q.get("rev") or p["rev"]) - 1) <= (0.02 if same else 0.1):
                # 영업이익 정의가 다르면(텐센트·BYD — stockanalysis opinc ≠ 经营溢利) 한 줄 안에서 섞지 않는다:
                # 동방재부에 있는 기간은 전부 동방재부 영업이익으로. 동방재부에 아직 없는 최근 기간만 원래 값.
                # 매출이 안 맞는 칸은 안 바꾼다(12/24 선화 01088 4Q25: 9개월 누계만 다시 쓰여 이익률이 18% → 6% 로 섰다).
                # 정의가 같으면 비어 있던 칸만 메운다.
                q = dict(q, opi=p["opi"])
            base[i] = q
        if mode == "경계":
            edge.append(key)
        if mode == "다시 쓴 기준":
            rst.append(key)
        out[key] = dict(sa, points=sorted(add + base, key=lambda p: p.get("end", "")), src="em")
        # '정체·적자' 규칙(hk_weak)이 잴 줄 — 이번에 새로 이은 곳은 잇기 전 점, 주기가 바뀐 곳은 전에 화면에 있던 줄, 튀었다고 안 쓰던 본토 해를
        # 이번에 쓰는 곳은 그 해들을 뺀 줄
        if not (plain or cn):
            old = [g[n0] for e, g in got.items() if n0 in g and not near(e, sp0)] if was else []
            HK_SHORT[key] = dict(sa, points=sorted(raw + points(old, "opi", n0), key=lambda p: p.get("end", "")))
        elif any(e[:4] <= fresh.get(key, "") for e in got):
            hk = [e for e, g in periods(own[key], cur, "营运收入").items() if step in g]
            HK_SHORT[key] = dict(out[key], points=[p for p in out[key]["points"] if p.get("end", "")[:4] > fresh[key] or near(p["end"], hk)])
        n_used[mode] = n_used.get(mode, 0) + 1

    # --- 끝까지 못 붙인 회사 — 분기가 아예 없거나(모멘타) 상장 서류의 옛 칸 두셋뿐인(매니코어 1Q20·1Q21) 곳. 야후 연간 실적(forecast.json, 추정이
    # 아닌 해)이 동방재부 연간 누계와 두 해 넘게 모두 천 단위까지 같으면 그 누계로 세운다. 옛 칸은 석 달 값이라 반기 줄에 섞지 않는다.
    try:
        actual = json.loads((HERE / "data" / "forecast.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        actual = {}
    for key, rec in em.items():
        sa, cum, yh = out.get(key) or {}, rec.get("cum") or {}, actual.get(key) or {}
        old = [p["end"] for p in sa.get("points") or [] if p.get("end")]
        if key in HK_WHOLE or sa.get("src") == "em" or len(old) > 3 or not cum or not yh.get("years"):
            continue
        cur = sa.get("cur") or yh.get("curFin") or ""
        ys = {k[-10:]: tot(v) / rate(cur, k[-10:]) for k, v in cum.items() if mon(k) == 12 and tot(v) and rate(cur, k[-10:])}
        prs = [(near(p["end"], ys), p) for p in yh["years"] if p.get("rev") and not p.get("est") and near(p["end"], ys)]
        step = cadence(cum)
        got = periods(cum, cur, "营运收入")
        if len(prs) >= 2 and all(abs(ys[e] / p["rev"] - 1) <= 1e-4 for e, p in prs) and \
                all(x < min((e for e, g in got.items() if step in g), default="") for x in old):
            k = closer([(got[e][12], p) for e, p in prs if 12 in got.get(e, {})])[0]
            if whole(key, sa, cum, cur, "营运收入", step, k, "야후 연간 실적으로 검산"):
                HK_LONG_WHY.pop(key, None)

    # --- 분기 회사의 가운데 빈 분기 하나 — 반기 누계에서 아는 분기를 빼면 남은 분기다(쯔진골드 4Q25 = 하반기 3,386.6 − 3분기 1,418.1).
    # 두 분기를 다 아는 반기가 둘 넘게 있고 그 합이 모두 0.5% 안이며, 나온 값이 앞뒤 분기 평균의 75~135% 일 때만 — 사업을 떼어 반기만
    # 다시 쓴 해(웨강인베스트먼트 2024)는 남은 분기가 반 토막으로 서므로 여기서 걸러진다.
    left = []
    for key, rec in em.items():
        sa = out.get(key) or {}
        ps = {p["end"]: p for p in sa.get("points") or [] if p.get("end") and p.get("rev")}
        if key in HK_WHOLE or sa.get("freq") != "Q" or not rec.get("cum") or len(ps) < 4 or half_yearly(list(ps.values())):
            continue
        q_of = lambda e, n: ps.get(near((date.fromisoformat(e) + timedelta(days=round(91.3 * n))).isoformat(), ps, 12))
        cur = sa.get("cur") or ""
        alien = {k[-10:] for k, v in rec["cum"].items() if foreign(k, v, cur)}
        got = periods(rec["cum"], cur, "营运收入")
        halves = [(g[6], q_of(e, -1), q_of(e, 0), e) for e, g in sorted(got.items()) if 6 in g and not alien & set(g[6]["use"])]
        know = [(w, a, b) for w, a, b, _ in halves if a and b and a["rev"] != b["rev"]]      # 반으로 가른 가짜 분기는 증거가 아니다
        if len(know) < 2 or any(abs((a["rev"] + b["rev"]) / w["rev"] - 1) > 0.005 for w, a, b in know):
            continue
        for w, a, b, e in halves:
            if bool(a) == bool(b):
                continue
            q, y, m = a or b, *divmod(int(e[:4]) * 12 + int(e[5:7]) - 3, 12)
            en = e if a else (date(y, m + 1, 1) - timedelta(days=1)).isoformat()             # 반기의 뒤 분기 · 앞 분기가 끝난 날
            rev, nb = w["rev"] - q["rev"], [q_of(en, -1), q_of(en, 1)]
            if rev <= 0 or not all(nb) or not 0.75 <= 2 * rev / (nb[0]["rev"] + nb[1]["rev"]) <= 1.35 or abs(rev / q["rev"] - 1) < 1e-4 or \
                    3 in got.get(near(en, got) or "", {}):                                     # 누계로 이미 나온 분기는 위에서 일부러 안 붙인 것이다
                continue
            mid = (date.fromisoformat(en) - timedelta(days=45)).isoformat()                   # 매출만 — 이익은 두 소스의 정의가 달라 못 뺀다
            new = {"end": en, "mid": mid, "label": q_label(en, mid), "rev": rev, "opi": None, "ni": None, "gp": None}
            out[key] = dict(out[key], points=sorted(out[key]["points"] + [new], key=lambda p: p.get("end") or ""))
            left.append(f"{key} {new['label']}")
    _cn_used = [k for k, ends in CN_A_ADDED.items()
                if any(p.get("end") in ends for p in (out.get(k) or {}).get("points") or [])]
    print(f"  홍콩 긴 이력에 본토(A주) 해를 보탬: {len(_cn_used):,}종목 {' '.join(_cn_used[:15])}")
    count = lambda ws: " · ".join(f"{a} {ws.count(a):,}" for a in sorted(set(ws), key=lambda a: -ws.count(a)))
    print(f"  홍콩 긴 이력(동방재부): {sum(n_used.values()):,}종목 앞 기간을 채움({' · '.join(f'{a} {b:,}' for a, b in n_used.items())}) · 본업 영업이익 {core:,}종목 · "
          f"못 쓴 {len(HK_LONG_WHY):,}종목({count(list(HK_LONG_WHY.values()))})")
    if HK_WHOLE:
        print(f"    한 줄을 통째로 세움 {len(HK_WHOLE):,}종목({count(list(HK_WHOLE.values()))}) {' '.join(HK_WHOLE)}")
    if cn_only:
        print(f"    본토 손익만으로 채움 {len(cn_only):,}종목 {' '.join(cn_only)}")
    if left:
        print(f"    반기 누계에서 아는 분기를 빼 채운 가운데 빈 분기 {len(left)}칸 {' '.join(left)}")
    if byhand:
        print(f"    공시에서 손으로 읽은 사업부 합으로 고치거나 채운 칸 {len(byhand)}칸 {' '.join(byhand)}")
    if moved:
        print(f"    그때는 다른 통화로 보고해 안 붙인 기간: {' '.join(f'{k}({n})' for k, n in moved.items())}")
    if rst or edge:
        print(f"    다시 쓴 기준으로 맞춤 {len(rst):,}종목 {' '.join(rst[:12])} · 맞닿은 칸만 맞음 {len(edge):,}종목 {' '.join(edge[:12])}")


def jp_fin_fix():
    """일본 분기 매출 가운데 stockanalysis 값이 **회사의 결산단신 누계와 어긋나는 칸**(data/jp_fin_fix.json, 12/24).
    win = 그 분기는 결산단신 누계에서 셈한 값을 쓴다(소지쓰 3Q24 가 −6,238억 엔, 가네마쓰 4분기가 한 해치였다).
    drop = 결산월을 바꾸며 생긴 겹친 점·다섯 달짜리 점. 숫자는 이 파일에 적지 않는다 — 값은 늘 financials_jp_old.json 에서 온다."""
    try:
        return json.loads((HERE / "data" / "jp_fin_fix.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


JP_OPI_FIX = [0]                 # stockanalysis 의 조정 영업이익 대신 회사 발표값을 쓴 칸 수(jp_unhalf)


def jp_unhalf(rec, old, n, win=()):
    """stockanalysis 는 일본 회사의 어떤 분기를 **반기를 둘로 나눈 값**으로 준다 — 쓰키시마 HD 2Q25 매출 283.2억 엔 = (248.2 + 318.2) ÷ 2.
    일본이 반기보고서로 바꾼 2024년 뒤에 많다(12/24 실측 298종목 · 488분기의 매출이 이랬다). 결산단신 누계에서 셈한 석 달치(old)가 있고,
    받은 값이 그 분기와 바로 옆 분기의 **평균과 백만 엔 안에서 같으면** 나눈 값이므로 공시 값으로 바꾼다. 매출·영업이익·순이익·총이익을 따로 본다."""
    if not rec or rec.get("freq") != "Q" or (rec.get("cur") or "JPY") != "JPY":
        return rec
    from datetime import date as _d
    q = {p["end"]: p for p in old["points"]}
    es, pts, hit = sorted(q), [], 0
    for p in rec.get("points") or []:
        new = None
        if p.get("end") in q:
            o, j = q[p["end"]], es.index(p["end"])
            side = [q[z] for z in es[max(j - 1, 0):j] + es[j + 1:j + 2]
                    if abs((_d.fromisoformat(z) - _d.fromisoformat(p["end"])).days) <= 100]
            for f in ("rev", "opi", "ni", "gp"):
                a, b = p.get(f), o.get(f)
                if a is not None and b is not None and abs(a - b) > 1.5e6 and any(
                        z.get(f) is not None and abs(b - z[f]) > 4e6 and abs(a - (b + z[f]) / 2) <= 1.1e6 for z in side):
                    new = dict(new or p)
                    new[f] = b
            # **영업이익은 회사가 발표한 값으로**(12/24). stockanalysis 는 일회성 손익을 뺀 '제 영업이익'을 준다 — 소니 1Q26 3,260억 엔(공시 1,635억),
            # 히타치 1Q26 4,814억(공시 3,736억), NRI 1Q26 +374억(공시 −605억). 매출이 0.5% 안에서 같은 분기(= 같은 기간·같은 기준)만 바꾼다 —
            # 매출까지 다르면 뒤에 다시 낸 값이거나 날짜가 밀린 것이라 손대지 않는다(시오노기 2Q23 은 단신 쪽이 전년 값이었다).
            a, b = (new or p).get("opi"), o.get("opi")
            if a is not None and b is not None and abs(a - b) > 1.5e6 and p.get("rev") and o.get("rev") and abs((new or p)["rev"] / o["rev"] - 1) <= .005:
                new = dict(new or p, opi=b)
                JP_OPI_FIX[0] += 1
            if p["end"] in win and o.get("rev"):              # 원문 누계로 확인한 칸(jp_fin_fix.json)
                if any(p.get(f) != o.get(f) for f in ("rev", "opi")):
                    new = dict(p, **{f: o.get(f) for f in ("rev", "opi", "ni", "gp")})
                    n[2] += 1
        hit += new is not None
        pts.append(new or p)
    if not hit:
        return rec
    n[0] += 1
    n[1] += hit
    return dict(rec, points=pts)


def jp_old_fin():
    """일본 옛 분기(2018~) — 실시간 서버가 JPX 공시 보관소의 옛 결산단신 XBRL 에서 뽑은 **누계**를 분기로 되돌린다.
    stockanalysis 는 20분기(5년)가 무료 한도라 그 앞이 비었다(회원님 10/30: "1Q18부터 장기로").
    누계는 같은 시작일의 앞 누계를 빼서 분기로 — 3개월짜리면 그대로. 받은 것은 data/financials_jp_old.json 에 남겨
    서버가 안 닿을 때도 쓴다."""
    path = HERE / "data" / "financials_jp_old.json"
    raw = {}
    if RT_URL and (rtget.due() or not path.exists()):              # 매번 받지 않는다 — 안 받으면 아래에서 지난 사본
        try:
            raw = rtget.get_json(RT_URL + "/api/jpfinraw", timeout=30, have=path)      # 서버 바이트 그대로 남긴 사본 — 같으면 304(None), 아래에서 그 사본(12/29)
            if raw:
                path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        except Exception as e:                                    # noqa: BLE001
            print(f"  ! 옛 결산단신 실적 받기 실패: {e}")
    if not raw:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    from datetime import date as _d, timedelta as _td

    def months(a, b):                                             # 날수로 센다 — 달 이름으로 세면 20일·15일 마감(키엔스 6/21~9/20)이 한 달 많아 1분기가 해마다 빠졌고(46곳, 12/24),
        return round(((_d.fromisoformat(b) - _d.fromisoformat(a)).days + 1) / 30.44)      # 결산월을 바꾼 해(니치덴 2021-09-21~2022-06-30)도 어긋났다
    try:                                                          # 자회사가 없어 단독 결산만 내는 회사 — 서버는 연결 자료만 읽어 통째로 비었다(12/24)
        nc = json.loads((HERE / "data" / "financials_jp_nc.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        nc = {}
    for key, spans in nc.items():
        raw[key] = {**spans, **(raw.get(key) or {})}
    out = {}
    for key, spans in raw.items():
        by_start = {}
        for span, row in spans.items():
            st, _, en = span.partition("/")
            if st and en and row.get("rev"):
                by_start.setdefault(st, []).append((en, row))
        q = {}
        for st, lst in by_start.items():
            lst.sort()
            prev = None
            for en, row in lst:
                m = months(st, en)
                if m == 3:
                    q[en] = dict(row)
                elif prev and months(st, prev[0]) == m - 3:
                    q[en] = {k: (row.get(k) - prev[1][k]) if row.get(k) is not None and prev[1].get(k) is not None else None
                             for k in ("rev", "opi", "ni", "gp")}
                prev = (en, row)
        pts = []
        for en in sorted(q):
            r = q[en]
            if not r.get("rev") or r["rev"] <= 0:
                continue
            mo = int(en[5:7])
            pts.append({"label": f"{(mo + 2) // 3}Q{en[2:4]}", "end": en,
                        "mid": (_d.fromisoformat(en) - _td(days=45)).isoformat(),
                        "rev": r["rev"], "opi": r.get("opi"), "ni": r.get("ni"),
                        "gp": r.get("gp")})     # 매출총이익(결산단신 첨부 손익계산서 — 실적 차트 GPM, 회원님 12/21)
        if len(pts) >= 2:
            out[key] = {"v": 1, "freq": "Q", "cur": "JPY", "src": "tdold", "points": pts}
    print(f"  일본 옛 분기(JPX 보관소): {len(out):,}종목 · {sum(len(v['points']) for v in out.values()):,}분기")
    return out


def hand_fin():
    """공시 원문에서 손으로 옮긴 분기 실적(data/financials_hand.json). 회원님 12/2: "앤트로픽 분기 실적, S-1 도 있는데 찾아서라도 넣어 봐."
    갓 상장한 회사는 10-Q 를 내기 전이라 SEC 회사 재무에 숫자가 없다 — 상장 서류(424B4)의 분기 손익표를 그대로 옮긴다.
    지어낸 값이 아니라 원문 값이고 출처(doc)를 같이 적는다. rank 가 가장 낮아 SEC·다른 소스가 그 분기를 주면 그쪽이 이긴다."""
    try:
        raw = json.loads((HERE / "data" / "financials_hand.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        return {}
    from datetime import date as _d, timedelta as _td
    out = {}
    for key, rec in raw.items():
        pts = []
        for en, rev, opi, ni in sorted(rec.get("q", [])):
            lab = f"{(int(en[5:7]) + 2) // 3}Q{en[2:4]}"
            pts.append({"label": lab, "q": lab, "end": en, "mid": (_d.fromisoformat(en) - _td(days=45)).isoformat(),
                        "rev": rev, "opi": opi, "ni": ni})
        if len(pts) >= 2:
            # win: 다른 소스가 틀린 칸이 있어 원문 값이 이겨야 하는 회사(리프트오프 — stockanalysis 가 1H24 를 반으로 나눠 1Q·2Q 에 같은 값)
            out[key] = {"v": 1, "freq": "Q", "cur": rec.get("cur") or "USD", "src": "handw" if rec.get("win") else "hand", "points": pts}
            if rec.get("opm"):
                out[key]["opmFix"], out[key]["opmNote"] = rec["opm"], rec.get("opm_note", "")
    print(f"  손으로 옮긴 분기 실적(공시 원문): {len(out):,}종목 · {sum(len(v['points']) for v in out.values()):,}분기")
    return out


_SEG_HAND_RAW = None


def seg_hand_raw():
    """data/seg_hand/<시장_코드>.json 을 한 번만 읽어 {열쇠: 기록} 으로. 사업부·지역은 eu_seg_hand 가, 실적(fin)은
    fin_from_seg_hand 가, 수주(ord)는 hand_ord 가 읽는다."""
    global _SEG_HAND_RAW
    if _SEG_HAND_RAW is None:
        _SEG_HAND_RAW = {}
        for p in sorted((HERE / "data" / "seg_hand").glob("*.json")):
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                print(f"  손값 파일 못 읽음 {p.name}: {e}")
                continue
            if r.get("key"):
                _SEG_HAND_RAW[r["key"]] = r
    return _SEG_HAND_RAW


def _near(points, end, days=20):
    """종료일이 스무 날 안쪽인 점(같은 기간). 없으면 None."""
    d, best = date.fromisoformat(end), None
    for q in points:
        if q.get("end"):
            g = abs((date.fromisoformat(q["end"]) - d).days)
            if g <= days and (best is None or g < best[0]):
                best = (g, q)
    return best[1] if best else None


def _step(pts):
    """점 간격이 석 달이면 3, 반년이면 6(화면의 half_yearly 와 같은 잣대). 못 가르면 None."""
    ends = sorted(p["end"] for p in pts if p.get("end"))
    if len(ends) < 2:
        return None
    gaps = sorted((date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(ends, ends[1:]))
    if half_yearly(pts) or gaps[0] >= 150:                         # 빠진 반기가 많아 간격이 1년씩이어도 반기다(중국생물제약)
        return 6
    return 3 if gaps[len(gaps) // 2] <= 130 else None


def fin_from_seg_hand(out):
    """**공시를 읽어 옮긴 옛 기간 실적·매출총이익을 빈 칸에**(12/24 — 회원님 "홍콩 반기 실적도 너무 적게 있더라 · 빈 칸들 전부 다 채워버리자").
    손값 파일(data/seg_hand/<시장_코드>.json)의 "fin": {"periods": [{end, months 3|6, rev, gp, opi, src}]} — 백만 단위, 화면과 같은 통화.
      ① 분기 회사에는 석 달 값만, 반기 회사에는 여섯 달 값만 쓴다(한 줄에 섞지 않는다). 화면에 숫자가 아예 없던 회사는 새로 세운다.
      ② 매출·영업이익은 그 기간 칸이 **아예 없을 때만**. 겹치는 기간의 매출이 우리 값과 2% 넘게 다른 회사(보고 기준이 다름)는 잇지 않는다.
         다만 손값이 화면의 모든 기간을 담고 두 배 넘게 길거나, "whole": true(공시의 부문 합 = 공시 매출인데 화면 값만 다른 곳 — 이신그룹)
         면 통째로 손값으로 바꾼다(핑안보험: 5분기 → 35분기, 기준 하나로).
         그 뒤 수집기가 다른 기준의 새 분기를 이으면 그 자리에 점선(marks)을 긋는다.
      ③ GPM 은 그 칸이 비었고 매출이 화면 값과 1% 안에서 같을 때만(같은 표의 매출총이익 ÷ 매출).
      ④ 겹치는 기간의 영업이익이 우리 정의와 다르면(매출의 2% 넘게) 새 칸의 영업이익은 비운다 — 이익률 선이 꺾인다.
      ⑤ 반기 회사라도 석 달 값이 화면의 모든 반기를 덮고 두 분기 합이 반기와 맞으면 분기로 올린다(본토·미국에도 상장된 홍콩 회사).
      ⑥ **화면 값이 틀린 것을 원문으로 확인한 칸**은 그 기간에 "win": true — 매출을 그 값으로 바꾸고, 같이 적은 opi·gp 도 바꾼다(null 이면 비운다,
         안 적으면 그대로 둔다). "drop": true 면 그 기간을 화면에서 뺀다(다섯 달짜리 토막 · 날짜가 밀린 점)."""
    try:
        from scrape_gp_jp import NONE as no_gp            # 원가 줄이 없는 일본 회사 — GPM 을 비워 두기로 한 곳
    except Exception:                                      # noqa: BLE001
        no_gp = {}
    med = lambda v: sorted(v)[len(v) // 2]
    n = {"new": 0, "gp": 0, "fix": 0}
    who = {"new": [], "gp": [], "whole": [], "up": [], "born": [], "fix": []}
    skip = []
    for k, rec in seg_hand_raw().items():
        by, gone = {3: {}, 6: {}}, []
        for p in (rec.get("fin") or {}).get("periods") or []:
            if not re.match(r"\d{4}-\d\d-\d\d$", str(p.get("end"))):
                continue
            if p.get("drop"):
                gone.append(p["end"])
            elif p.get("months") in by and (p.get("rev") or 0) > 0:
                by[p["months"]][p["end"]] = p
        if not by[3] and not by[6] and not gone:
            continue
        cur = out.get(k) or {}
        if cur.get("points") and cur.get("cur") and rec.get("cur") and cur["cur"] != rec["cur"]:
            skip.append(f"{k} 통화 {cur['cur']}≠{rec['cur']}")
            continue
        short = (dict(cur) if cur.get("points") else None) if k.startswith("hk:") else ""      # '정체·적자' 규칙은 채우기 전 점으로(hk_weak)
        pts = [dict(p) for p in dedup_points(cur.get("points") or [])] if cur.get("freq") in ("Q", "H") else []
        if k.startswith("hk:"):
            pts = [dict(p) for p in fold_fake_quarters(pts)]
        nfix = 0                                           # ⑥
        for e in gone:
            q = _near(pts, e, 7)
            if q:
                pts = [x for x in pts if x is not q]
                nfix += 1
        kind = _step(pts)
        for e, h in (by[kind] if kind else {}).items():
            q = _near(pts, e) if h.get("win") else None
            if q:
                q["rev"] = round(h["rev"] * 1e6)
                for f in ("opi", "gp"):
                    if f in h:
                        q[f] = None if h[f] is None else round(h[f] * 1e6)
                        if f == "gp":
                            q.pop("gpr", None)
                nfix += 1
        if nfix:
            who["fix"].append(k)
            n["fix"] += nfix
        if len(pts) >= 2 and kind is None:
            skip.append(f"{k} 화면 값의 기간 간격이 들쭉날쭉")
            continue
        if len(pts) < 2:                                   # 화면에 숫자가 없던 회사(연간만 있던 메이디·패스트리테일링 등) — 새로
            kind = 3 if len(by[3]) >= 4 else 6 if len(by[6]) >= 3 else None
            if kind is None:
                skip.append(f"{k} 새로 세우기엔 기간이 적음")
                continue
            pts = []
        elif kind == 6 and len(by[3]) >= 8:                # ⑤ 반기 → 분기
            q3 = [dict(p) for p in by[3].values()]
            half = [p for p in pts if p["end"] >= "2018-03-01"]
            pair = []
            for p in half:
                b = _near(q3, p["end"])
                a = _near(q3, (date.fromisoformat(p["end"]) - timedelta(days=91)).isoformat()) if b else None
                pair.append((a["rev"] + b["rev"]) * 1e6 / p["rev"] if a and b and p.get("rev") else None)
            if half and all(x is not None for x in pair) and sum(abs(x - 1) <= .02 for x in pair) >= .8 * len(pair):
                kind, pts = 3, []
                who["up"].append(k)
        mine = by[kind]
        if not mine:
            if nfix:
                out[k] = dict(cur, points=pts)
                if short != "":
                    HK_SHORT.setdefault(k, short)
            else:
                skip.append(f"{k} {'분기' if kind == 3 else '반기'} 회사인데 손값은 {'반기' if kind == 3 else '분기'}뿐")
            continue
        both = [(h, q) for e, h in mine.items() for q in [_near(pts, e)] if q and q.get("rev")]
        rat = [h["rev"] * 1e6 / q["rev"] for h, q in both]
        same = not rat or sum(abs(x - 1) <= .02 for x in rat) >= .8 * len(rat)
        whole = False
        if not same:
            base = [p for p in pts if p["end"] >= "2018-01-31"]
            miss = [p for p in base if not _near(list(mine.values()), p["end"])]
            if (len(mine) >= 2 * len(base) or rec["fin"].get("whole")) and all(p["end"] > max(mine) for p in miss):
                whole = True
        dop = [abs(h["opi"] * 1e6 - q["opi"]) / q["rev"] for h, q in both if h.get("opi") is not None and q.get("opi") is not None]
        opi_ok = whole or len(dop) < 2 or med(dop) <= .02
        gp_ok = not (k.startswith("jp:") and k[3:] in no_gp)

        def point(h):
            e = h["end"]
            mid = (date.fromisoformat(e) - timedelta(days=45 if kind == 3 else 90)).isoformat()
            g = h.get("gp") if gp_ok else None
            return {"label": q_label(e, mid) if kind == 3 else h_label(e, mid), "end": e, "mid": mid, "rev": round(h["rev"] * 1e6),
                    "opi": round(h["opi"] * 1e6) if opi_ok and h.get("opi") is not None else None,
                    "gp": round(g * 1e6) if g is not None and -1 <= g / h["rev"] <= 1 else None}
        add, extra = [], {}
        if whole:
            tail = [p for p in pts if p["end"] > max(mine) and not _near(list(mine.values()), p["end"])]
            new_ = [point(h) for h in mine.values()]
            for q in new_:                                 # 손값에 영업이익이 없으면 화면에 있던 값을 둔다
                b = _near(pts, q["end"]) if q["opi"] is None else None
                near_ = b and b.get("rev") and abs(b["rev"] / q["rev"] - 1)       # 매출이 같은 칸만(세리아 4Q23 은 연간 값이 분기 칸에 있었다)
                if b and b.get("opi") is not None and near_ is not None and (near_ <= .02 or rec["fin"].get("whole") and near_ <= .5):
                    q["opi"] = b["opi"]
                    if q["gp"] is None and near_ <= .02 and b.get("gpr") is not None:
                        q["gpr"] = b["gpr"]
            pts = new_ + tail
            who["whole"].append(k)
            if tail:
                extra["marks"] = [[(q_label if kind == 3 else h_label)(tail[0]["end"], tail[0].get("mid", "")), "매출 기준이 다름"]]
        elif same:
            for e in sorted(mine):
                if _near(pts, e):
                    continue
                nb = min(pts, key=lambda q: abs((date.fromisoformat(q["end"]) - date.fromisoformat(e)).days), default=None)
                if nb and nb.get("rev") and not rat and not .1 <= mine[e]["rev"] * 1e6 / nb["rev"] <= 10:     # 단위가 어긋난 것
                    skip.append(f"{k} {e} 이웃 기간과 열 배 넘게 다름")
                    continue
                add.append(point(mine[e]))
        else:
            skip.append(f"{k} 겹치는 {len(rat)}칸 매출이 다름(가운뎃값 {med(rat):.2f}배)")
        ngp = 0
        if gp_ok and not whole:
            for h, q in both:
                if h.get("gp") is not None and q.get("gp") is None and q.get("gpr") is None and \
                        abs(h["rev"] * 1e6 / q["rev"] - 1) <= .01 and -1 <= h["gp"] / h["rev"] <= 1:
                    q["gpr"] = h["gp"] / h["rev"]
                    ngp += 1
        if not (add or ngp or whole or nfix or k in who["up"]):
            continue
        if not cur.get("points") or cur.get("freq") not in ("Q", "H"):
            who["born"].append(k)
        if short != "":
            HK_SHORT.setdefault(k, short)
        out[k] = dict({a: b for a, b in cur.items() if a not in ("points", "none")}, **extra, freq="Q", cur=cur.get("cur") or rec.get("cur"),
                      src=cur.get("src") if cur.get("points") and not whole else "hand",
                      points=sorted(pts + add, key=lambda p: p["end"]))
        n["new"] += len(add) if not whole else len(mine)
        n["gp"] += ngp
        if add:
            who["new"].append(k)
        if ngp:
            who["gp"].append(k)
    print(f"  공시에서 읽은 옛 실적(seg_hand 의 fin): 기간 {n['new']:,}칸 · {len(who['new']):,}곳 · GPM {n['gp']:,}칸 · {len(who['gp']):,}곳"
          f" · 새로 세운 회사 {len(who['born'])} {who['born'][:12]} · 통째로 {len(who['whole'])} {who['whole'][:12]} · 반기→분기 {len(who['up'])} {who['up'][:12]}"
          f" · 원문으로 바로잡은 칸 {n['fix']} · {len(who['fix'])}곳")
    if skip:
        print(f"    안 이은 곳 {len(skip)}: " + " · ".join(skip[:40]))


WIKI_FC_NI = {}       # 종목 -> (결산기 끝, 회사 예상 순이익) — financials_jp_wiki.json 의 fc


def jp_wiki_fin():
    """일본 분기 실적 스냅샷(InvestingWiki jp_financials — 결산단신 XBRL). GitHub Actions 에서 못 부르므로(MCP) 손으로 떠
    data/financials_jp_wiki.json 에 둔다. 분기가 통째로 빈 회사만 떠 왔고, rank 가 가장 낮아 있는 값은 안 덮는다.
    「YYYY/M期 kQ」 → 그 분기 끝 달. 결산기를 바꾼 해(12달이 아닌 해)는 분기 경계를 모르므로 버린다."""
    try:
        raw = json.loads((HERE / "data" / "financials_jp_wiki.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        return {}
    import calendar
    from datetime import date as _d, timedelta as _td
    out = {}
    for key, rec in raw.items():
        if (rec.get("fc") or {}).get("ni") is not None:          # 회사 통기 예상의 순이익 — 연간 표(ann_fallback)가 PER 을 낸다
            WIKI_FC_NI[key] = (rec["fc"].get("end"), rec["fc"]["ni"])
        fys = sorted({(int(p[:4]), int(p[5:p.index("期")])) for p, *_ in rec.get("q", [])})
        bad, prev = set(), None
        for y, m in fys:
            if prev and (y * 12 + m) - (prev[0] * 12 + prev[1]) != 12:
                bad.add((y, m))
            prev = (y, m)
        by_end = {}
        for p, basis, rev, opi, ni in rec.get("q", []):
            y, m, k = int(p[:4]), int(p[5:p.index("期")]), int(p[-2])
            if (y, m) in bad or basis not in ("reported", "derived") or not rev or rev <= 0:
                continue
            em = y * 12 + (m - 1) - 3 * (4 - k)
            ey, emo = em // 12, em % 12 + 1
            en = _d(ey, emo, calendar.monthrange(ey, emo)[1]).isoformat()
            by_end[en] = {"label": f"{(emo + 2) // 3}Q{en[2:4]}", "end": en,
                          "mid": (_d.fromisoformat(en) - _td(days=45)).isoformat(), "rev": rev, "opi": opi, "ni": ni}
        pts = [by_end[e] for e in sorted(by_end)]
        if len(pts) >= 2:
            out[key] = {"v": 1, "freq": "Q", "cur": "JPY", "src": "wiki", "points": pts}
    print(f"  일본 분기 스냅샷(InvestingWiki): {len(out):,}종목 · {sum(len(v['points']) for v in out.values()):,}분기")
    return out


def last_end(rec):
    pts = (rec or {}).get("points") or []
    return pts[-1].get("end", "") if pts else ""


def merge_fin(a, b):
    """한 종목에 두 소스가 있으면 합친다.

    SEC 는 1Q19 까지 깊지만 **실적 발표가 아니라 10-Q 가 올라와야** 값이 생긴다.
    그 사이가 며칠에서 몇 주다 — 루멘텀은 8/11 에 6월 분기를 발표했는데 SEC 쪽은
    3월 분기에서 멈춰 있었다. stockanalysis 는 발표 당일 반영되지만 20분기뿐이다.

    그래서 갈아치우지 않고 **깊은 쪽을 뼈대로 삼고 빠진 최근 분기를 메운다.**
    겹치는 분기는 공식 자료(SEC)를 남긴다. 통화가 다르면 섞지 않는다 — 그건
    같은 회사의 다른 보고 기준이라 한 막대그래프에 올리면 안 된다.
    """
    if not a:
        return b
    if not b:
        return a
    if a.get("freq") != b.get("freq") or (a.get("cur") or "") != (b.get("cur") or ""):
        # 섞지 않는다 — 통화나 주기가 다르면 같은 막대그래프에 못 올린다.
        # 고를 때는 **점이 많은 쪽**이 먼저다. 최신만 보면 방금 받은 한 분기짜리가
        # 스무 분기짜리를 밀어낸다.
        ka = (len(a.get("points") or []), last_end(a))
        kb = (len(b.get("points") or []), last_end(b))
        return a if ka >= kb else b

    # 뼈대는 **점이 많은 쪽**, 겹치는 분기는 **공식 자료 쪽**을 남긴다.
    #   sec   미국 공식 재무제표
    #   tdnet 일본 공식 결산단신 — 발표 당일에 나온다
    #   sa    stockanalysis — 20분기로 깊지만 일본은 며칠 늦는다
    # 예전에는 'sec 이면 뼈대' 하나로만 갈랐는데, 일본은 sec 이 없어서 그 규칙이
    # 아무 일도 안 했다. 그러면 TDnet 이 방금 받아온 새 분기가 stockanalysis 의
    # 헌 줄에 덮여 사라진다.
    rank = {"sec": 3, "tdnet": 2, "mix": 1, "sa": 1, "yahoo": 0, "tdold": -1, "wiki": -2, "hand": -2, "handw": 4}
    pa, pb = rank.get(a.get("src"), 0), rank.get(b.get("src"), 0)
    base, extra = (a, b) if len(a.get("points") or []) >= len(b.get("points") or []) else (b, a)
    win = a if pa >= pb else b               # 겹치는 분기를 가져갈 쪽
    lose = b if win is a else a
    by_end = {p["end"]: p for p in lose.get("points") or [] if p.get("end")}
    by_end.update({p["end"]: p for p in win.get("points") or [] if p.get("end")})
    pts = [by_end[e] for e in sorted(by_end)]
    # **겹치는 분기에서 이긴 쪽에 영업이익이 비면 진 쪽 값으로 채운다.** SEC 에
    # OperatingIncomeLoss 를 안 다는 회사(일라이릴리·셰브런·머크·DHI… 미국 409종목)는
    # 영업이익률 선이 통째로 빠졌다(회원님 10/30). 종료일이 52/53주 회계력으로 며칠씩
    # 어긋나므로 열흘 안이면 같은 분기로 본다.
    lose_pts = [p for p in lose.get("points") or [] if p.get("end") and p.get("opi") is not None]
    filled = 0
    for i, p in enumerate(pts):
        if win.get("src") == "handw":   # 원문 값이 이기는 회사는 빈 영업이익을 남의 기준(중단사업 포함 등)으로 채우지 않는다
            break
        if p.get("opi") is not None or not p.get("end"):
            continue
        e = date.fromisoformat(p["end"])
        near = min(lose_pts, key=lambda q: abs((date.fromisoformat(q["end"]) - e).days), default=None)
        if near and abs((date.fromisoformat(near["end"]) - e).days) <= 10:
            pts[i] = dict(p, opi=near["opi"])
            filled += 1
    # 매출총이익도 같은 식으로(12/21 실적 차트 GPM) — 이긴 쪽 칸에 GP 가 없으면 진 쪽의 GP÷매출(같은 소스끼리 나눈 비율)을 gpr 로.
    lose_gp = [p for p in lose.get("points") or [] if p.get("end") and p.get("rev") and (p.get("gp") is not None or p.get("gpr") is not None)]
    if lose_gp:
        for i, p in enumerate(pts):
            if p.get("gp") is not None or p.get("gpr") is not None or not p.get("end"):
                continue
            e = date.fromisoformat(p["end"])
            near = min(lose_gp, key=lambda q: abs((date.fromisoformat(q["end"]) - e).days))
            if abs((date.fromisoformat(near["end"]) - e).days) <= 10:
                pts[i] = dict(p, gpr=near["gpr"] if near.get("gpr") is not None else near["gp"] / near["rev"])
    mixed = len(pts) > len(base.get("points") or []) or filled > 0
    out = dict(base)
    out["points"] = pts
    out["src"] = "mix" if mixed else base.get("src")
    if not out.get("eps") and extra.get("eps"):
        out["eps"] = extra["eps"]
    return out


FIN = load_fin()
# 수집기가 틀린 분기 총매출을 공시 값으로 칸 단위로 덮는다 — 화면 분기 이름 기준이라 pack_fin 뒤에 부른다(data/fin_cells.json — 세븐&아이·다카시마야·어플라이드디지털, 12/10).
# 사업부 손값을 채우다 '부문 합 ≠ 총매출'로 드러난 것. 틀린 값보다 원문 값.
FIN_DROP = {}


def _fin_from_seg_ai():
    """AI 가 옛 공고로 이은 사업부(seg_hand_ai.json)가 있는데 실적 차트에 그 분기·반기 총매출이 없으면, 사업부 합(= 공고 총매출,
    3% 안으로 검산한 것)으로 칸을 새로 넣는다. 있는 칸은 안 건드린다 — 사업부 그림의 기간 축이 실적 차트를 따라가서, 총매출이
    없으면 옛 사업부가 안 보였다(12/17 우시앱텍: 야후가 1Q25 부터라 2022~24 사업부가 잘렸다). 통화가 같을 때만."""
    n = 0
    for key, st in _SEG_HAND_AI.items():
        fp = FIN_PK.get(key)
        if not fp or fp.get("freq") not in ("Q", "H"):
            continue
        hf = HERE / "data" / "seg_hand" / (key.replace(":", "_") + ".json")
        try:
            hrec = json.loads(hf.read_text(encoding="utf-8")) if hf.exists() else {}
        except ValueError:
            hrec = {}
        cur = hrec.get("cur") or st.get("cur")
        if (cur or "").upper() != (fp.get("cur") or "").upper():
            continue
        m = 3 if fp["freq"] == "Q" else 6
        from scrape_fin_intl import label_of as _lo
        have = {p[0] for p in fp["points"]}
        add = []
        for r in ((hrec.get("seg") or {}).get("periods") or []) + (st.get("periods") or []):
            if r.get("months") != m:
                continue
            lab = _lo(r["end"]) if m == 3 else h_label(r["end"])
            tot = sum(x for x in (r.get("v") or {}).values() if x and x > 0)
            if lab not in have and tot > 0:
                add.append([lab, round(tot * 1e6), None])
                have.add(lab)
        if add:
            fp["points"] = sorted(fp["points"] + add, key=lambda p: _lab_key(p[0]))
            n += len(add)
    print(f"  사업부 합으로 채운 총매출 칸(AI 옛 공고): {n:,}칸")


def _gp_late():
    """pack 뒤에 붙은 분기(위 두 함수 — JD·니오 3Q21, dual_fill — 트립닷컴 2020)의 GPM. load_fin 때는 그 분기가 없어 못 붙인다.
    gp_notes_us.json 의 late({분기 이름: 비율}) — 화면에 있는 분기의 빈칸에만 넣는다(12/24)."""
    try:
        st = json.loads((HERE / "data" / "gp_notes_us.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        return
    n = 0
    for sym, r in st.items():
        fp = FIN_PK.get("us:" + sym)
        if not fp or fp.get("freq") != "Q" or not r.get("late"):
            continue
        name = {per_index(p[0]): p[0] for p in fp["points"]}
        g = fp.get("gpm")
        cell = {per_index(g[0]) + i: c for i, c in enumerate(g[1]) if c != "."} if g else {}
        add = {per_index(lab): chr(0x400 + round(v * 200)) for lab, v in r["late"].items() if -1 <= v <= 1}
        add = {i: c for i, c in add.items() if i in name and i not in cell}
        cell.update(add)
        if add and len(cell) >= 2:
            a, b = min(cell), max(cell)
            fp["gpm"] = [name[a], "".join(cell.get(i, ".") for i in range(a, b + 1))]
            n += len(add)
    print(f"  뒤에 붙은 분기의 GPM: {n:,}칸")


def _gp_cells():
    """이미 실려 있던 틀린 GPM 칸을 공시 값으로 덮는다(data/gp_cells.json — 12/24). 있는 칸만 바꾸고, "new" 표시가 있는 것만 빈칸에도 넣는다."""
    try:
        cells = json.loads((HERE / "data" / "gp_cells.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        return
    n = 0
    for key, by in cells.items():
        fp = FIN_PK.get(key)
        g = (fp or {}).get("gpm")
        if not g or fp.get("freq") not in ("Q", "H"):
            continue
        name = {per_index(p[0]): p[0] for p in fp["points"]}
        cell = {per_index(g[0]) + i: c for i, c in enumerate(g[1]) if c != "."}
        for lab, c in by.items():
            i = per_index(lab) if lab[1:2] == fp["freq"] else None
            if i in name and (i in cell or c.get("new")) and -1 <= c["gpm"] <= 1:
                cell[i] = chr(0x400 + round(c["gpm"] * 200))
                n += 1
        a, b = min(cell), max(cell)
        fp["gpm"] = [name[a], "".join(cell.get(i, ".") for i in range(a, b + 1))]
    print(f"  틀린 GPM 칸 고침(gp_cells.json): {n:,}칸")


def _fin_cells():
    try:
        cells = json.loads((HERE / "data" / "fin_cells.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        return
    n = 0
    for key, by in cells.items():
        # "drop": true — 수집기가 한 분기 밀려 아직 안 낸 분기까지 세운 줄(테라다인 4Q26·1Q27)을 뺀다. 사업부 이어 붙이기도 그 분기는 건너뛴다.
        drop = {lab for lab, c in by.items() if c.get("drop")}
        if drop and FIN_PK.get(key):
            FIN_PK[key]["points"] = [p for p in FIN_PK[key]["points"] if p[0] not in drop]
            FIN_DROP[key] = drop
            n += len(drop)
        # 사이트에 아예 없는 분기(TSMC 2Q20 등)는 새 줄로 넣는다 — 영업이익은 원문에 있을 때만.
        # 반기(H) 회사도 같다(골드필즈 2H22) — 칸 이름의 Q/H 가 freq 와 맞는 것만.
        fq = (FIN_PK.get(key) or {}).get("freq")
        if fq in ("Q", "H"):
            have = {p[0] for p in FIN_PK[key]["points"]}
            add = [[lab, c["rev"], c.get("opi")] for lab, c in by.items()
                   if c.get("rev") and lab not in have and lab[1:2] == fq]
            if add:
                FIN_PK[key]["points"] = sorted(FIN_PK[key]["points"] + add, key=lambda p: _lab_key(p[0]))
                n += len(add)
                # 새로 넣은 분기가 최신이면 last(분기 끝 날짜)도 올린다 — 안 그러면 「수치 있음 ✓」가 안 붙는다.
                if fq == "Q":
                    lab = FIN_PK[key]["points"][-1][0]
                    m = re.match(r"([1-4])Q(\d\d)$", lab)
                    if m:
                        q, yy = int(m.group(1)), 2000 + int(m.group(2))
                        end = f"{yy}-{q * 3:02d}-{30 if q in (2, 3) else 31}"
                        if end > (FIN_PK[key].get("last") or ""):
                            FIN_PK[key]["last"] = end
        for p in (FIN_PK.get(key) or {}).get("points") or []:   # 화면에 쓰는 [분기, 매출, 영업이익]
            c = by.get(p[0])
            if not c or c.get("drop"):
                continue
            p[1] = c["rev"]
            if "opi" in c:
                p[2] = c["opi"]
            n += 1
    print(f"  총매출 칸 고침(fin_cells.json): {n:,}칸")
FIN_PK = {}
NEWEST_MON = 0
NQ_STAT = {}


# 조정 EBITDA · FCF · FCF−SBC 마진(회원님 12/17 로블록스 — "OP 가 항상 적자로 나와서 의미가 없다").
# 대상: 최근 4분기 중 영업적자가 한 번이라도 있거나, 주식보상비가 매출의 5% 이상인 미국 회사. 나머지는 영업이익률만.
# 값은 **최근 4분기 합**(분기 현금흐름은 들쭉날쭉) ÷ 매출(부킹을 주 지표로 내는 회사는 부킹 = 매출 + 이연매출 증감).
#   조정 EBITDA = 영업이익 + 감가상각 + 주식보상(+ 부킹 회사는 이연매출 증감 − 이연원가 증감) — 자체 계산, 회사 공식 수치 아님
#   FCF = 영업현금흐름 − 설비투자 · FCF−SBC = FCF − 주식보상
# 재료는 data/cashflow.json(scrape_cf.py · cf.yml). FIN_PK[key]["mg"] = {"b": 부킹이면 1, "p": [[분기, ebitda, fcf, fcf-sbc], ...]}
MG_BOOK = {"us:RBLX"}       # scrape_cf.BOOKINGS 와 같은 목록
MG_MIN_REV = 20e6           # 4분기 매출이 이보다 작으면(매출 없는 신약 회사 등) 비율이 수천 % 라 그리지 않는다


def attach_mg():
    try:
        cfs = json.loads((HERE / "data" / "cashflow.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        cfs = {}
    n = 0
    for key, f in FIN_PK.items():
        e2l = f.pop("_e2l", None) or {}
        rec = cfs.get(key[3:]) if key.startswith("us:") else None
        raw = FIN.get(key) or {}
        if not rec or not rec.get("q") or f.get("freq") != "Q" or raw.get("freq") != "Q":
            continue
        book = key in MG_BOOK
        cf = {r[0]: r for r in rec["q"]}
        cfd = [(date.fromisoformat(k), r) for k, r in cf.items()]

        def cf_at(e):
            if e in cf:
                return cf[e]
            d0 = date.fromisoformat(e)
            hit = [r for d, r in cfd if abs((d - d0).days) <= 7]
            return hit[0] if hit else None
        fp = sorted((p for p in raw.get("points") or [] if p.get("end") and p.get("rev") is not None), key=lambda p: p["end"])
        rows = []
        for p in fp:
            c = cf_at(p["end"])
            rows.append((p["end"], p["rev"], p.get("opi"), c))
        out = []
        last_sbc = None
        for i in range(3, len(rows)):
            w = rows[i - 3:i + 1]
            span = (date.fromisoformat(w[-1][0]) - date.fromisoformat(w[0][0])).days
            if not 250 <= span <= 300 or any(r[3] is None for r in w):
                continue                                          # 네 분기가 이어져 있고 현금흐름이 다 있어야
            rev4 = sum(r[1] for r in w)
            c = [r[3] for r in w]
            den = rev4
            if book:
                if any(len(x) < 7 or x[5] is None for x in c):
                    continue
                den = rev4 + sum(x[5] for x in c)
            if rev4 < MG_MIN_REV or den <= 0:
                continue
            fcf = sum(x[1] - x[2] for x in c)
            sbc = None if any(x[3] is None for x in c) else sum(x[3] for x in c)
            eb = None
            if sbc is not None and all(r[2] is not None for r in w) and all(x[4] is not None for x in c):
                eb = sum(r[2] for r in w) + sum(x[4] for x in c) + sbc
                if book:
                    eb = None if any(x[6] is None for x in c) else eb + sum(x[5] - x[6] for x in c)
            lab = e2l.get(w[-1][0])
            if not lab:
                d0 = date.fromisoformat(w[-1][0])
                lab = next((l for e, l in e2l.items() if abs((date.fromisoformat(e) - d0).days) <= 7), None)
            if not lab:
                continue
            r4 = lambda v: None if v is None else round(v / den, 4)
            out.append([lab, r4(eb), r4(fcf), r4(None if sbc is None else fcf - sbc)])
            if i == len(rows) - 1 and sbc is not None:
                last_sbc = sbc / rev4
        if len(out) < 4:
            continue
        recent = [p.get("opi") for p in fp[-4:]]
        loss = any(v is not None and v < 0 for v in recent)
        if not (loss or (last_sbc is not None and last_sbc >= 0.05)):
            continue
        f["mg"] = {"b": 1, "p": out} if book else {"p": out}
        n += 1
    print(f"  현금흐름 마진(조정 EBITDA·FCF·FCF−SBC): {n:,}곳 · 현금흐름 받은 곳 {len(cfs):,}")


def attach_nq():
    """다음 분기 매출 가이던스 — 실적 차트 맨 오른쪽 「1Q27E」 칸(회원님 12/11). FIN_PK[key]["nq"] = [분기, 값, 출처].

    미국: 보도자료 전망 문단(briefs_us.json — 전문에서 읽은 nq, 없으면 1,000자 발췌)의 다음 분기 매출 전망 중간값.
          보도자료가 우리 최신 분기를 발표한 그 자료일 때만(분기 끝 5~80일 뒤) — 차트가 한 분기 뒤처졌으면 엉뚱한 칸에 붙는다.
    일본: guide_site.json 의 다음 분기 누계 전망(_q) − 같은 공시의 실적 누계, 또는 3분기 발표 뒤 연간 전망 − 1~3분기 실적.
          지난 결산기 연간 실적(결산단신)이 우리 네 분기 합과 3% 안일 때만 — 매출 정의가 다르면 빼기가 엉터리가 된다.
    둘 다 직전 분기 매출의 0.6~1.7배 밖이면 버린다(연간 전망·지난 실적이 섞인 것). 틀린 값보다 빈칸."""
    import nqguide
    try:
        br = json.loads((HERE / "data" / "briefs_us.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        br = {}
    try:
        gs = json.loads((HERE / "data" / "guide_site.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        gs = {}

    def qlab(ym):                                   # "2027-03" -> 분기 이름(화면과 같은 규칙: 한가운데 날짜)
        return q_label(f"{ym}-{calendar.monthrange(int(ym[:4]), int(ym[5:7]))[1]:02d}")

    def mspan(a, b):                                # "2026-04" ~ "2026-09" -> 6달
        return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1

    def jp_same_def(g, revs):
        """지난 결산기 연간 실적(결산단신)과 우리 분기 네 칸 합이 맞나."""
        for fy, st in sorted(g.items(), reverse=True):          # 가장 최근 결산기부터
            if fy.startswith("_") or not isinstance(st, dict) or not (st.get("실제") or [None])[0]:
                continue
            labs = [qlab(fy)]
            i = per_index(labs[0])
            if i is None:
                continue
            four = [revs.get(per_name(i - j, "Q")) for j in range(4)]
            if all(four):
                return abs(sum(four) / st["실제"][0] - 1) < 0.03
        return None

    n = {"us": 0, "jp": 0, "op": 0}
    for key, f in FIN_PK.items():
        pts = f.get("points") or []
        if f.get("freq") != "Q" or len(pts) < 5 or not pts[-1][1] or pts[-1][1] <= 0:
            continue
        li = per_index(pts[-1][0])
        if li is None:
            continue
        nxt, last_rev, last_end = per_name(li + 1, "Q"), pts[-1][1], f.get("last") or ""
        mkt, code = key.split(":", 1)
        cand = []
        if mkt == "us" and (f.get("cur") or "USD") == "USD":
            b = br.get(code) or {}
            try:
                days = (date.fromisoformat(b.get("date", "")) - date.fromisoformat(last_end)).days
            except ValueError:
                days = -1
            if 5 <= days <= 80:
                # 전문에서 읽은 nq 가 비었으면 1,000자 발췌로 한 번 더(META "$73-76 billion" 이 빈 목록에 가려졌다 — 12/11)
                got = (b["nq"] if isinstance(b.get("nq"), list) and b["nq"] else []) or nqguide.candidates(b.get("outlook"))
                cand = [(v, "us", None) for v, _ in got]   # 미국 영업이익 전망은 GAAP·조정 기준이 섞여 안 싣는다
        elif mkt == "jp" and (f.get("cur") or "JPY") == "JPY":
            g = gs.get(key) or {}
            revs = {p[0]: p[1] for p in pts if p[1]}
            ops = {p[0]: p[2] for p in pts if p[2] is not None}
            if jp_same_def(g, revs) is False:
                continue
            for end, r in (g.get("_q") or {}).items():         # ① 다음 분기(누계) 전망
                fc = r.get("fc") or []
                if qlab(end) != nxt or not fc or fc[0] is None or (r.get("pub") or "") <= last_end:
                    continue
                fo = fc[1] if len(fc) > 1 else None          # 영업이익 전망(같은 공시·같은 정의)
                if r.get("src") == "ir" or (not r.get("base_end") and r.get("months") == 3):
                    cand.append((fc[0], "jp_q", fo))
                elif (r.get("base") and r["base"][0] is not None and r.get("base_end") == last_end[:7]
                      and r.get("start") and r.get("months", 0) - mspan(r["start"][:7], r["base_end"]) == 3):
                    bo = r["base"][1] if len(r["base"]) > 1 else None
                    cand.append((fc[0] - r["base"][0], "jp_q", fo - bo if fo is not None and bo is not None else None))
            if not cand:                                         # ② 3분기 발표 뒤 — 연간 전망 − 9개월 실적
                for fy, st in g.items():
                    if fy.startswith("_") or not isinstance(st, dict) or qlab(fy) != nxt or "실제" in st:
                        continue
                    fc = st.get("3Q")
                    later = [x for x in ((g.get("_r") or {}).get(fy) or []) if x[0] > last_end and x[1] and x[1][0]]
                    if later:
                        fc = max(later, key=lambda x: x[0])[1]
                    nine = [revs.get(per_name(li - j, "Q")) for j in range(3)]
                    if fc and fc[0] and all(nine) and jp_same_def(g, revs):
                        nine_o = [ops.get(per_name(li - j, "Q")) for j in range(3)]
                        fo = fc[1] if len(fc) > 1 and fc[1] is not None and all(o is not None for o in nine_o) else None
                        cand.append((fc[0] - sum(nine), "jp_fy", fo - sum(nine_o) if fo is not None else None))
        vals = {}
        for v, src, op in cand:
            if v and 0.6 <= v / last_rev <= 1.7:
                vals.setdefault(round(v / last_rev, 3), (v, src, op))
        if len(vals) == 1:
            v, src, op = next(iter(vals.values()))
            f["nq"] = [nxt, int(round(v)), src]
            # 영업이익률 가이던스(회원님 12/11) — 회사 전망에 영업이익이 있을 때만. -50%~80% 밖이면 정의가 섞인 것이라 버린다.
            if op is not None and -0.5 <= op / v <= 0.8:
                f["nq"].append(int(round(op)))
                n["op"] += 1
            n[mkt] += 1
    # ── 회사 가이던스가 없으면 애널리스트 컨센서스(회원님 12/11: "컨센·가이던스·추정치 채워, 시총 상위부터") ──
    # data/nq_cons.json = {"asof", "stocks": {key: {end, rev, op?, n?, cur, src}}}. 야후(미·일·홍)·FnGuide(한국) 분기 추정 평균.
    # 다음 분기(우리 최신 분기 바로 뒤)·같은 통화·직전 분기의 0.6~1.7배일 때만. 화면 막대 위에 「컨센」이라고 적는다.
    # 자동 수집(data/nq_cons_auto.json — cons.yml, 야후 0q·+1q)을 먼저, 없으면 손으로 모은 스냅샷(data/nq_cons.json — 한국 FnGuide 포함).
    def _load(name):
        try:
            return json.loads((HERE / "data" / name).read_text(encoding="utf-8")).get("stocks", {})
        except (OSError, ValueError):
            return {}
    cands = {}
    for name in ("nq_cons.json", "nq_cons_auto.json"):          # 뒤엣것(자동)이 앞에 선다
        for key, c in _load(name).items():
            qs = c.get("q") or [c]
            cands[key] = [dict(x, cur=c.get("cur"), src=c.get("src")) for x in qs] + cands.get(key, [])
    n["cons"] = 0
    for key, cs in cands.items():
        f = FIN_PK.get(key)
        if not f or f.get("nq") or f.get("freq") != "Q":
            continue
        pts = f.get("points") or []
        if not pts or not pts[-1][1] or pts[-1][1] <= 0:
            continue
        li = per_index(pts[-1][0])
        if li is None:
            continue
        # 크기 검사: 직전 분기의 0.6~1.7배, **또는 전년 같은 분기의 0.6~1.7배**(회원님 12/12 — 닌텐도처럼 연말 분기가 1.85배로 뛰는
        # 계절성 회사가 직전 분기 잣대에 걸려 빠졌다. 정의가 다른 값(아멕스 1.85배·인포시스 95배)은 전년 잣대에도 걸린다).
        yago = next((p[1] for p in pts if p[0] == per_name(li - 3, "Q") and p[1]), None)
        okz = lambda v: 0.6 <= v / pts[-1][1] <= 1.7 or (yago and yago > 0 and 0.6 <= v / yago <= 1.7)
        c = next((x for x in cs if x.get("rev") and x.get("end") and q_label(x["end"]) == per_name(li + 1, "Q")
                  and (x.get("cur") or "") == (f.get("cur") or "USD") and okz(x["rev"])), None)
        if not c:
            continue
        f["nq"] = [per_name(li + 1, "Q"), int(round(c["rev"])), "cons"]
        if c.get("op") is not None and -0.5 <= c["op"] / c["rev"] <= 0.95:   # SK하이닉스 81% 같은 실제 고마진이 있다
            f["nq"].append(int(round(c["op"])))
        n["cons"] += 1
    NQ_STAT.update(n)
    print(f"  다음 분기 가이던스(E칸): 미국 {n['us']:,} · 일본 {n['jp']:,} · 영업이익 전망까지 {n['op']:,} · 컨센서스 {n['cons']:,}")


def load_live():
    """`scrape_live_us.py` 가 3분마다 쓰는 미국 발표 속보(8-K 시각·실제 EPS)."""
    p = HERE / "data" / "live_us.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError):
        return {}


LIVE = load_live()


def load_last_times():
    """회사마다 지난번 실제 발표 시각 — 예정 시각을 어림하는 데 쓴다.

    일본은 TDnet 공시 시각(earnings_jp_past.json), 미국은 8-K 접수 시각을
    scrape_live_us.py 가 쌓아 둔 것(live_us.json 의 typical, 동부 시각).
    """
    jp = {}
    try:
        rows = json.loads((HERE / "data" / "earnings_jp_past.json")
                          .read_text(encoding="utf-8")).get("rows", [])
    except (ValueError, OSError):
        rows = []
    for r in sorted(rows, key=lambda r: r.get("date", "")):
        t = r.get("time") or ""
        if re.fullmatch(r"\d\d:\d\d", t):
            jp[r["code"]] = t
    try:
        us = json.loads((HERE / "data" / "live_us.json")
                        .read_text(encoding="utf-8")).get("typical", {})
    except (ValueError, OSError):
        us = {}
    return jp, us


JP_LAST_TIME, US_LAST_TIME = load_last_times()
# **8-K 보도자료에서 읽은 이번 분기를 차트에 얹는다.** SEC 회사 재무는 10-Q 가
# 나와야(며칠~몇 주 뒤) 그 분기가 생긴다. 보도자료 표는 발표 그 순간 나오고,
# 전년 같은 분기 열이 SEC 수치와 맞는 것만 실렸다(pr_table.read). 같은 분기를
# SEC 가 이미 주면 그쪽이 이긴다 — 여기서는 비어 있을 때만 더한다.
for _sym, _rec in LIVE.items():
    _p = _rec.get("pr")
    _f = FIN.get("us:" + _sym)
    if not _p or not _f or _f.get("freq") != "Q" or not _p.get("end"):
        continue
    _pts = _f.get("points") or []
    _end = date.fromisoformat(_p["end"])
    if any(abs((date.fromisoformat(x["end"]) - _end).days) <= 40 for x in _pts if x.get("end")):
        continue
    _pts.append({"end": _p["end"], "mid": (_end - timedelta(days=45)).isoformat(),
                 "rev": _p["rev"], "opi": _p.get("opi"), "ni": _p.get("ni"), "pr": 1})
    _pts.sort(key=lambda x: x.get("end") or "")
    _f["points"] = _pts
    _f["prLast"] = {"eps": _p.get("eps"), "url": _rec.get("url", ""), "end": _p["end"]}

# 방금 나온 실제 EPS 를 실적 수치에 얹는다 — scrape_fin 은 SEC 10-Q 를 기다리느라
# 늦다. 같은 분기가 이미 있으면 그대로 둔다(나중에 받은 정식 값이 이긴다).
for _sym, _rec in LIVE.items():
    _e = _rec.get("eps")
    if not _e:
        continue
    _f = FIN.setdefault("us:" + _sym, {})
    _eps = _f.setdefault("eps", {})
    _done = _eps.setdefault("done", [])
    if not any(x.get("period") == _e["period"] for x in _done):
        _done.append(dict(_e))


# ── 기준이 바뀐 부문 정리 ────────────────────────────────────────────
# 회사는 사업부 구분을 통째로 갈아엎는다. HPE 가 Compute·Storage·Intelligent Edge
# 를 Cloud&AI·Networking 으로 바꿨고, ADM·엔테그리스·메디목스도 그랬다. 그런데
# 옛 이름과 새 이름이 한 표에 다 실려 오면 **막대에 열두 줄이 서고 그중 셋만
# 최근 값이 있다.** 나머지 아홉은 뒤가 잘린 유령이라 색만 차지한다.
# 재보니 부문 차트 2,327종목 중 **806종목(35%)**이 그랬다.
#
# 그래서 **지금 쓰는 기준만 남긴다.** 최근 두 분기에 값이 한 번도 없는 부문은
# 옛 기준이므로 뺀다. 옛 기준으로만 채워지던 앞쪽 분기도 같이 잘라낸다 —
# 안 자르면 새 기준 셋이 전부 빈 막대가 앞에 늘어선다.
SEG_TAIL = 2         # 이 분기 수 안에 값이 없으면 '지금 안 쓰는 부문'
SEG_MIN_FILL = 0.5   # 살아 있는 부문의 절반도 안 차는 앞 분기는 잘라낸다


def _last_at(pts, val, i):
    """그 부문이 마지막으로 값을 가진 칸의 자리. 없으면 -1."""
    for j in range(len(pts) - 1, -1, -1):
        if val(pts[j], i) is not None:
            return j
    return -1


def current_basis(rec, lenient=True, selective=False):
    """지금 쓰는 부문 기준만 남긴다. 남길 게 없으면 None."""
    names, pts = rec.get("names") or [], rec.get("pts") or []
    if len(names) < 2 or not pts:
        return rec
    val = lambda r, i: r[i + 1] if i + 1 < len(r) else None

    # 0) **값이 똑같은 두 줄은 같은 부문이다.** 회사가 부문 이름을 바꾸는 동안
    #    한동안 옛 이름과 새 이름이 둘 다 실린다. 아이하트미디어가 그랬다 —
    #    1Q23~3Q23 의 여섯 줄 중 셋이 나머지 셋과 **원 단위까지 같은 값**이라
    #    그 세 칸의 막대가 정확히 두 배였다. 겹치는 분기의 값이 하나도 안 어긋나면
    #    같은 것으로 보고 합친다(값이 다르면 손대지 않는다 — 진짜 다른 부문이다).
    same = {}
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            both = [(val(r, i), val(r, j)) for r in pts
                    if val(r, i) is not None and val(r, j) is not None]
            if both and all(a_ == b_ for a_, b_ in both):
                same.setdefault(i, []).append(j)
    if same:
        drop = set()
        for i, js in same.items():
            if i in drop:
                continue
            for j in js:
                if j in drop:
                    continue
                # **최근까지 값이 있는 쪽 이름을 남긴다.** 이름을 바꿨으면 새
                # 이름이 뒤까지 이어지므로, 그쪽이 지금 회사가 쓰는 표기다.
                hi, lo = ((i, j) if _last_at(pts, val, i) >= _last_at(pts, val, j)
                          else (j, i))
                merged = [val(r, hi) if val(r, hi) is not None else val(r, lo) for r in pts]
                pts = [[r[0]] + [(merged[k] if x == hi else val(r, x))
                                 for x in range(len(names))]
                       for k, r in enumerate(pts)]
                drop.add(lo)
        if drop:
            live0 = [i for i in range(len(names)) if i not in drop]
            names = [names[i] for i in live0]
            pts = [[r[0]] + [val(r, i) for i in live0] for r in pts]
            rec = {**rec, "names": names, "pts": pts}

    # 1) 상계·조정 줄. 값이 대부분 음수인 것은 부문이 아니다(쌓으면 막대가 파인다).
    #    이름으로 거르지 않는 이유는 소스마다 표기가 달라서다 — 부호가 확실하다.
    #    이건 기준이 바뀐 것이 아니므로 **앞 분기를 자르는 근거로 쓰지 않는다.**
    keep = []
    for i in range(len(names)):
        vs = [v for v in (val(r, i) for r in pts) if v is not None]
        if vs and sum(1 for v in vs if v < 0) * 2 >= len(vs):
            continue
        keep.append(i)

    # 2) 최근 두 분기에 값이 없는 부문 = 옛 기준
    tail = pts[-SEG_TAIL:]
    live = [i for i in keep if any(val(r, i) is not None for r in tail)]
    if len(live) < 2:
        # 최근 분기가 통째로 빈 기록(꼬리를 아직 못 받은 종목)에는 손대지 않는다.
        # 멀쩡한 차트를 지우는 쪽이 더 나쁘다.
        live, dead = keep, []
    else:
        dead = [i for i in keep if i not in set(live)]
    if len(live) < 2:
        return None

    # **개편과 수집 구멍을 가른다.** 옛 부문이 끊긴 것만 보면 둘이 똑같이 생겼다.
    #   개편  — 옛 이름이 죽고 **새 이름이 그 자리에 선다**
    #   구멍  — 옛 이름이 끊기기만 하고 새로 생긴 것이 없다(우리가 못 받았거나
    #           그 사업을 팔았다)
    # 구멍인데 개편으로 보고 자르면 멀쩡한 5년치가 두 칸이 된다. 셈프라가
    # 그랬다 — 제출 서류에서 부문 둘만 잡혀 나머지 둘이 죽은 것처럼 보였다.
    # 그래서 **새 이름이 실제로 등장할 때만** 옛 부문을 빼고 앞을 자른다.
    # 부문 i 가 값을 가진 구간 (첫 분기, 마지막 분기)
    def span(i):
        js = [j for j in range(len(pts)) if val(pts[j], i) is not None]
        return (js[0], js[-1]) if js else None

    born = []
    if dead:
        # '새 이름'은 **옛 기준이 한 해 넘게 돌아간 뒤에야** 처음 값이 생긴 부문이다.
        # 처음에는 '옛 기준이 끝난 뒤 등장한 이름'만 새 이름으로 쳤는데, 새 기준의
        # 10-Q 가 싣는 **전년 재표시 비교치**는 옛 기준과 몇 분기 겹쳐 등장한다 —
        # 코히어런트가 그랬다. 새 부문(Datacenter…)이 재표시된 3Q24 에 이미 값이
        # 있어 개편으로 못 보고 두 기준을 같이 쌓았고, 그 두 칸의 막대가 두 배였다.
        first_dead = min((sp[0] for i in dead if (sp := span(i))), default=0)
        last_dead = max((sp[1] for i in dead if (sp := span(i))), default=0)
        # 옛 기준과 **한 해 넘게 나란히 있던** 이름은 후신이 아니다(11/05 CAT: 건설 부문이 벌크 초기 칸에 빠져 2017 년부터
        # 나오는 바람에 '새 이름'으로 잡혀, 그 뒤 몇 년을 같이 있던 에너지 부문 값이 옛 기준으로 지워졌다). 재표시 비교치가
        # 겹치는 건 넉 분기 안이다(코히어런트).
        born_old = [i for i in live if (sp := span(i)) and sp[0] >= first_dead + 4]
        born = [i for i in born_old if span(i)[0] >= last_dead - 4] if lenient else born_old
        if born != born_old:
            # 겹친 기간에 끊긴 이름들의 합이 남은 이름들의 합과 같으면(±15%) **같은 매출을 두 기준으로 나눈 것**이다(로우스) —
            # 그때는 예전 규칙대로 자른다. 다르면 서로 다른 부문이 나란히 있던 것이다(CAT).
            rat = []
            for r in pts:
                d_ = sum(val(r, i) or 0 for i in dead)
                l_ = sum(val(r, i) or 0 for i in live)
                if d_ and l_ and all(val(r, i) is not None for i in dead if span(i)):
                    rat.append(d_ / l_)
            rat.sort()
            if rat and 0.85 <= rat[len(rat) // 2] <= 1.15:
                born = born_old
        if not born:
            # 개편이 아니다(수집 구멍이거나 판 사업). 끊긴 부문도 그대로 둔다 —
            # 뒤가 빈 막대는 '그 사업이 거기서 끝났다'는 사실이고, 지우면 그
            # 사실이 없어진다. 셈프라가 이 경우다 — 제출 서류에서 부문 둘만
            # 잡혀 나머지 둘이 죽은 것처럼 보였다.
            dead, live = [], keep
    if not dead and len(live) == len(names):
        return rec

    # 2b) **이름만 바꾼 부문 하나는 이어 붙인다.** 사라진 부문이 하나, 새로 생긴
    #     부문이 하나이고 둘의 기간이 겹치지 않으면 같은 사업을 이름만 바꾼 것이다
    #     (캐터필러의 'Energy and Transportation' -> 'Power & Energy'). 그걸 기준
    #     변경으로 보고 잘라 버리면 멀쩡한 5년치가 두 칸으로 준다.
    #     **둘 다 하나일 때만** 한다 — 여럿이 한꺼번에 갈리면 진짜 개편이라
    #     어느 것이 어느 것의 후신인지 알 길이 없다(HPE 가 그랬다).
    if len(dead) == 1 and len(live) >= 2:
        old = dead[0]
        so = span(old)
        fresh = [i for i in live if (sp := span(i)) and so and sp[0] > so[1]]
        if so and len(fresh) == 1:
            new = fresh[0]
            merged = []
            for r in pts:
                a_, b_ = val(r, old), val(r, new)
                merged.append(b_ if b_ is not None else a_)
            names = list(names)
            pts = [[r[0]] + [(merged[j] if i == new else val(r, i))
                             for i in range(len(names))]
                   for j, r in enumerate(pts)]
            dead = []                       # 이어 붙였으니 자를 이유가 없다

    # 3) **기준이 바뀐 지점에서 자른다.** 옛 부문이 마지막으로 값을 가진 분기까지가
    #    옛 기준이다. 그 앞을 남겨 두면 새 부문 자리가 빈 채로 막대가 서고, 기준이
    #    바뀌는 칸에서 높이가 껑충 뛴다(캐터필러가 그랬다 — 'Energy and
    #    Transportation' 이 'Power & Energy' 로 바뀌면서 마지막 두 칸만 키가 컸다).
    #
    #    부문이 **없어지지 않고 새로 생기기만** 했으면 기준이 바뀐 게 아니다.
    #    그때는 자르지 않는다 — 사업 하나가 늘어난 것뿐이라 옛 분기도 다 맞다.
    start = 0
    if dead:
        # **새 기준의 첫 분기부터** 남긴다. 깨끗한 교대면 '옛 기준 마지막 + 1'과
        # 같은 자리다. 재표시 비교치가 옛 기준과 겹치는 회사(코히어런트)는 그
        # 비교치가 새 기준의 첫 분기이므로, '옛 기준 마지막 + 1'로 자르면 멀쩡한
        # 새 기준 두 분기를 함께 버리게 된다.
        old_end = max((sp[1] for i in dead if (sp := span(i))), default=-1)
        news = [sp[0] for i in born if (sp := span(i))]
        start = min(news) if news else old_end + 1
    # **옛 기준도 남긴다(11/02).** 예전에는 여기서 개편 전 분기를 잘라 버려, 회사가 실제로 낸 옛 사업부 숫자가 빈칸이 됐다
    # (미국·일본 1.4만 칸 — 인텔·마이크론·릴리·엔비디아 2018~). 화면(segChart)이 이미 '지금 기준 / 옛 기준' 두 그림으로
    # 가르므로(회원님 10/30 "둘 다 보여줘, 옛 기준은 최대한"), 여기서는 새 기준 분기에서 옛 이름만 비우고 앞은 그대로 넘긴다.
    if os.environ.get("SEG_CUT_OLD") != "1":
        live_s = set(live)
        born_s = set(born)
        # 새 기준 분기에서 옛 이름을 비우는 것은 **그 칸에 같은 매출이 두 기준으로 함께 실렸을 때만**(옛 이름들의 합과 새 이름들의
        # 합이 ±20% 안)이다(11/05 퀀타: 'Underground and Infrastructure' 가 2020 년에 이름만 바뀌어 '새 이름'으로 잡히자
        # 2020~2023 칸의 전력 부문 값이 통째로 지워져 그 열두 분기가 반쪽이 됐고, 그래서 화면에서 빠졌다).
        def _blank(j, r):
            if j < start:
                return False
            if not selective:
                return True
            d_ = sum(val(r, i) or 0 for i in dead)
            b_ = sum(val(r, i) or 0 for i in born_s) or sum(val(r, i) or 0 for i in live)
            return not d_ or not b_ or 0.8 <= d_ / b_ <= 1.25
        rows = [[r[0]] + [(val(r, i) if (i in live_s or not _blank(j, r)) else None) for i in keep] for j, r in enumerate(pts)]
        rows = [r for r in rows if any(v is not None for v in r[1:])]
        if len(rows) < 2:
            return None
        return {**rec, "names": [names[i] for i in keep], "pts": rows}
    rows = [[r[0]] + [val(r, i) for i in live] for r in pts[start:]]
    # 겹침 구간을 빼고 나면 값이 하나도 없는 칸이 남을 수 있다(재표시는 전년
    # 비교치만 있어 그 사이 분기가 빈다). 빈 칸을 그대로 두면 매출 0 으로
    # 읽히므로 칸째 뺀다 — 라벨이 분기 이름이라 건너뛴 것이 그대로 보인다.
    rows = [r for r in rows if any(v is not None for v in r[1:])]
    # 새 기준으로 두 분기도 안 되면 그릴 것이 없다. 옛 기준을 섞어 그리느니
    # 이번 분기는 비워 둔다 — 다음 분기가 쌓이면 저절로 살아난다.
    if len(rows) < 2:
        return None
    return {**rec, "names": [names[i] for i in live], "pts": rows}


SEG_HK_SNAP = 20     # 스냅샷 날짜와 총매출 종료일이 이만큼 안이면 같은 기간으로 본다


def jp_hist_records():
    """일본 부문별 매출의 **옛 분기 이력** — EDINET DB(有報·四半期報告書·決算短信).

    오래 "EDINET 은 연간뿐"이라 적어 두었는데 그건 매개변수를 안 써 본 것이었다
    (35차 떠보기). `?period=quarterly` 를 붙이면 아식스가 연간 82행 -> **분기
    223행**이 되고 FY2015 까지 거슬러 올라간다. TDnet 은 목록이 한 달치뿐이라
    이 종목의 부문 막대가 두 칸(2025-06·2026-06)밖에 없었다.

    받아 온 값은 **누계(ytd)**라 그대로 쓰면 막대가 계단처럼 커진다. 되돌리는
    규칙은 TDnet·SEC 쪽과 같은 생각이되, 이 소스에만 있는 함정이 셋이다.

    * **분기마다 이름이 일본어와 영어로 갈린다.** 아식스는 1·2분기에
      `Other Region`, 3분기에 `その他` 로 온다. 이름으로만 빼면 짝이 없어져
      그 분기가 통째로 빈다(실측 94%). **회계연도 안에서만** 묶는다 —
      연도를 넘어 묶으면 東アジア(동아시아)와 東南・南アジア(동남아)가 붙는다.
      같은 분기에 함께 나온 적이 있으면 서로 다른 부문이다.
    * **4분기는 신고되지 않는다.** 3분기 누계까지만 있고 결산은 有報의 연간
      값뿐이라 `연간 − 3분기 누계`로 되살린다. **3분기가 있을 때만** 한다 —
      2024년부터 일본이 四半期報告書를 없애고 半期報告書로 바꿔서 반기까지만
      오는 해가 있는데, 거기서 `연간 − 반기`를 4분기에 앉히면 하반기 전체가
      한 칸에 들어간다.
    * **결산기말이 몇 월인지 안 알려준다.** (회계연도, 분기)만 온다. 그래서
      열두 달을 다 넣어 보고 **우리가 이미 가진 총매출과 가장 잘 맞는 달**을
      고른다. 잘 맞는 달이 없으면 그 종목은 싣지 않는다 — 어림으로 날짜를
      붙이면 막대가 한 분기씩 밀린다.
    """
    p = HERE / "data" / "segments_jp_hist.json"
    if not p.exists():
        return {}
    try:
        stocks = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError) as e:
        print(f"  ! segments_jp_hist.json 읽기 실패: {e}")
        return {}
    out, tossed, moved = {}, 0, 0
    for key, v in stocks.items():
        rows = v.get("q") or []
        if not rows:
            continue
        big = set()
        per = jp_hist_quarters(rows, v.get("rows") or [], big)
        if len(per) < JP_HIST_MIN_Q:
            continue
        fin = {q["end"]: q.get("rev")
               for q in (FIN.get(key) or {}).get("points") or [] if q.get("rev")}
        endmon, err = jp_hist_endmon(per, fin)
        if endmon is not None and err > JP_HIST_MAX_ERR and _jp_two_months(per, fin, endmon):
            err = 0.0
        if endmon is None or err > JP_HIST_MAX_ERR:
            tossed += 1
            continue
        was = jp_hist_months(per, fin, endmon)
        when = {k: jp_hist_end(k[0], k[1], was.get(k[0], endmon)) for k in per}
        moved += bool(was)
        # **총매출과 어긋나는 칸은 싣지 않는다.** 결산 분기를 되살리다 보면
        # 부문 몇 개가 빠진 채 한 칸이 만들어진다. 우리는 그 분기의 회사
        # 전체 매출을 이미 아니까, 안 맞으면 그 칸만 뺀다 — 종목을 통째로
        # 버리는 것보다 낫고, 틀린 막대를 세우는 것보다는 훨씬 낫다.
        for k in list(per):
            f = fin.get(when[k])
            for n in jp_hist_subtotals(per[k], f) if f and f > 0 else ():
                del per[k][n]
            if f and f > 0 and abs(sum(per[k].values()) - f) / f > (.015 if k in big else JP_HIST_MAX_CELL) or k in big and not (f and f > 0):
                del per[k]
        if was:                          # 바꾼 해는 이력의 해 이름이 겹친다 — 같은 날짜가 둘이면 총매출에 가까운 쪽
            for k in sorted(per):
                twin = [x for x in per if x != k and when[x] == when[k]]
                off = lambda x: abs(sum(per[x].values()) / fin[when[x]] - 1) if fin.get(when[x]) else 9    # noqa: E731
                if twin and (off(k), k) > min((off(x), x) for x in twin):
                    del per[k]
        if len(per) < JP_HIST_MIN_Q:
            tossed += 1
            continue
        names = sorted({n for row in per.values() for n in row},
                       key=lambda n: -sum(row.get(n, 0) for row in per.values()))
        pts = []
        for k in sorted(per, key=when.get):
            pts.append([when[k]] + [per[k].get(n) for n in names])
        # 일본어 이름 -> 영문명. TDnet 꼬리는 영문명으로 오므로(Energy Partner Company)
        # 이게 없으면 꼬리가 안 붙어 오늘 낸 분기가 통째로 빠진다(도쿄전력 3Q26, 10/29).
        en = {}
        for row in rows:
            if _jp_plain(row[2]) in names and row[3]:
                en[_jp_plain(row[2])] = _jp_plain(row[3])
        out[key] = {"v": 1, "axis": "사업부문", "names": names, "pts": pts, "en": en}
    if tossed:
        print(f"  segments_jp_hist.json: 총매출과 안 맞아 뺀 종목 {tossed:,}")
    if moved:
        print(f"  segments_jp_hist.json: 결산월을 바꿔 두 달로 나눠 놓은 종목 {moved:,}")
    return out


JP_HIST_MIN_Q = 6         # 이만큼은 나와야 이력이라 할 만하다
JP_HIST_MAX_ERR = 0.05    # 총매출과 이보다 어긋나면 날짜·부문이 잘못 맞은 것이다
JP_HIST_MAX_CELL = 0.10   # 한 칸이 이보다 어긋나면 그 칸만 뺀다


def jp_hist_subtotals(row, f):
    """한 분기 칸 {부문: 값} 에 섞인 **소계 줄** 이름들 -> 튜플(없으면 빈 것).

    EDINET 이력은 소계(油脂事業 = 油脂・油糧 + 加工油脂, '報告セグメント計')를 부문과 나란히 준다. 합이 총매출 f 를 넘고,
    그 줄들을 빼면 0.4% 안으로 맞고, 뺄 줄마다 **다른 줄 둘 이상의 합과 같을 때만** 소계로 본다."""
    tol = max(.004 * f, 2.1e6)
    over = sum(row.values()) - f
    if over <= .005 * f:
        return ()
    names = [n for n in row if row[n] > 0]
    if not 3 <= len(names) <= 16:
        return ()

    def is_sum(n):
        rest = [row[x] for x in names if x != n and row[x] < row[n]]
        lim = max(2.1e6, .003 * row[n])
        return any(abs(sum(c) - row[n]) <= lim for k in range(2, min(6, len(rest)) + 1) for c in itertools.combinations(rest, k))
    for k in (1, 2, 3):
        for c in itertools.combinations(names, k):
            if abs(sum(row[n] for n in c) - over) <= tol and all(is_sum(n) for n in c):
                return c
    return ()


def jp_hist_end(fy, q, endmon):
    """(회계연도, 분기, 결산기말 달) -> 그 분기의 종료일(월말)."""
    m, y = endmon - 3 * (4 - q), fy
    while m <= 0:
        m, y = m + 12, y - 1
    return f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


JP_SEG_PLAIN = re.compile(r"business|segment|division|branch|member|services?|related|bussiness|事業|部門|関連|セグメント|サービス|その他の?")


def _jp_pair_cost(a, b):
    """같은 해 두 이름이 한 부문일 비용(낮을수록 그럴듯) 또는 None(한 부문일 수 없다).

    누계가 줄면 다른 부문이다. 비용 = 이웃 분기 누계가 달 수에 맞게 늘었는지(로그) − 이름 닮은 덤."""
    seq = sorted([(q, v, 0) for q, v in a["q"].items()] + [(q, v, 1) for q, v in b["q"].items()])
    dev = 0
    for (q0, v0, s0), (q1, v1, s1) in zip(seq, seq[1:]):
        if s0 == s1:
            continue
        if v0 <= 0 or v1 < v0 * .995:
            return None
        dev = max(dev, abs(math.log(v1 / v0 / (q1 / q0))))
    bare = lambda ks: ks | {JP_SEG_PLAIN.sub("", k) for k in ks} - {""}        # '사업·부문' 같은 말은 이름을 가르지 않는다  # noqa: E731
    sim = max(SequenceMatcher(None, x, y).ratio() for x in bare(a["k"]) for y in bare(b["k"]))
    if dev > math.log(2.5) and not (sim >= .8 and dev <= math.log(6)):
        return None
    return (min(dev, .5) if sim >= .8 else dev) - .8 * sim


def _jp_pair_up(L, R):
    """왼쪽 이름들과 오른쪽 이름들의 짝 -> [(왼쪽, 오른쪽)]. 전체 비용이 가장 낮은 짝짓기에서, 그 짝을 빼면 전체가 뚜렷이 나빠지는 것만."""
    gap = .9                                        # 짝을 안 지을 때의 벌점 — 한쪽에만 있는 부문(새로 생김·없어짐)
    cost = {}
    for a in L:
        for b in R:
            if not set(L[a]["q"]) & set(R[b]["q"]):
                c = _jp_pair_cost(L[a], R[b])
                if c is not None and c < gap:
                    cost[a, b] = c
    if not cost:
        return []
    A = sorted({a for a, _ in cost})
    B = sorted({b for _, b in cost})
    if len(B) > 11 or len(A) > 14:                  # 이름이 너무 많으면(2^n) 이름이 거의 같은 것만
        return [(a, b) for (a, b), c in cost.items() if c <= -.6
                and all(c2 - c >= .25 for (x, y), c2 in cost.items() if (x == a) != (y == b))]

    def solve(ban=None):
        best = {0: (0, None)}
        trail = []
        for a in A:
            nxt = {}
            for m, (c0, _) in best.items():
                if m not in nxt or c0 + gap < nxt[m][0]:
                    nxt[m] = (c0 + gap, (m, None))
                for j, b in enumerate(B):
                    c = cost.get((a, b))
                    if c is None or m >> j & 1 or (a, b) == ban:
                        continue
                    k = m | 1 << j
                    if k not in nxt or c0 + c < nxt[k][0]:
                        nxt[k] = (c0 + c, (m, b))
            trail.append(nxt)
            best = nxt
        k = min(best, key=lambda x: (best[x][0], x))
        tot, got = best[k][0], []
        for a, t in zip(reversed(A), reversed(trail)):
            k, b = t[k][1]
            if b is not None:
                got.append((a, b))
        return tot, got
    tot, got = solve()
    return [p for p in got if solve(p)[0] - tot >= .2]


def jp_hist_merge(qmap):
    """한 회계연도 안에서 분기마다 갈린 이름을 묶는다 -> {이름: 대표이름}.

    EDINET DB 는 회사가 붙인 꼬리표를 제 나름대로 옮겨 적어 같은 부문이 분기마다 딴 이름으로 온다(후지 '電子部品組立機' ↔
    'ロボットソリューション', 일본ISK 'Dental Related' ↔ 'デンタル関連事業'). 이름과 **누계가 달 수에 맞게 늘었는지**를 함께 재서
    전체가 가장 잘 맞는 짝짓기를 고르고, 다른 짝짓기와 비슷비슷하면 안 묶는다 — 잘못 묶으면 합은 맞고 부문 값만 틀려 아무도 모른다
    (12/24 — 전에는 일본어 이름끼리는 무조건 '똑같다'로 나와 가나다 차례로 묶였다)."""
    cl = {}
    for q, d in qmap.items():
        for nm, (rev, e) in d.items():
            c = cl.setdefault(nm, {"q": {}, "k": {seg_key(nm)}, "m": [nm]})
            c["q"][q] = rev
            if e:
                c["k"].add(seg_key(e))
    for t in (2, 3):                               # 1분기 이름 ↔ 2분기 이름, 그다음 (1·2분기) ↔ 3분기 이름
        L = {n: c for n, c in cl.items() if t not in c["q"] and min(c["q"]) < t}
        R = {n: c for n, c in cl.items() if t in c["q"]}
        for a, b in _jp_pair_up(L, R):
            keep, drop = (a, b) if max(cl[a]["q"]) > max(cl[b]["q"]) else (b, a)      # 대표는 마지막 분기에 쓰인 이름
            cl[keep] = {"q": {**cl[a]["q"], **cl[b]["q"]}, "k": cl[a]["k"] | cl[b]["k"], "m": cl[a]["m"] + cl[b]["m"]}
            del cl[drop]
    return {n: r for r, c in cl.items() for n in c["m"]}


def _jp_plain(nm):
    """'Specialty Chemicals Member' -> 'Specialty Chemicals'. XBRL 이름의 꼬리말은 이름이 아니다 — TDnet 첨부 쪽은 떼고 와서
    두 소스가 안 이어졌다(4092 일본화학 — 최근 분기가 이력에 안 붙었다, 12/24)."""
    return re.sub(r"(?<=\w)\s*(?:Reportable\s*Segments?\s*)?Members?$", "", nm) or nm


def _jp_bad_quarters(cum):
    """한 해 {부문: {분기: 누계}} -> 못 믿을 분기들. 누계는 늘기만 한다 — 눈에 띄게(매출의 0.2%) 줄었으면 그 분기 이름표가 돌아갔거나(다카라홀딩스
    2531 상반기: 바이오 자리에 해외 주류 465억) 나눔이 바뀐 것이다. 분기끼리 빼면 **합은 매출과 맞고 부문 값만 틀려** 아무도 모른다(12/24)"""
    tot = sum(max(d.values()) for d in cum.values() if d)
    bad = set()
    for a, b, top in ((1, 2, 2.8), (2, 3, 1.9)):
        both = [(d[a], d[b]) for d in cum.values() if a in d and b in d and d[a] > 0]
        fell = [(x, x - y) for x, y in both if x - y > max(.002 * tot, 2.1e6)]
        # 투자 부문처럼 정말 깎이는 곳이 있다 — 크게(그 부문의 4할·매출의 1%) 줄었거나, 줄어든 만큼 다른 부문이 껑충 뛰었을 때만
        if any(z > .4 * x and z > .01 * tot for x, z in fell) or fell and any(y > top * x and y - top * x > .005 * tot for x, y in both):
            bad.add(b)
    if 3 in bad and any(1 in d and 2 in d and d[1] > 0 and not 1.4 <= d[2] / d[1] <= 2.8 for d in cum.values()):
        bad.add(2)
    if 2 in bad and any(2 in d and 3 in d and d[2] > 0 and not 1.15 <= d[3] / d[2] <= 1.9 for d in cum.values()):
        bad.add(3)
    return bad


def jp_hist_quarters(rows, annual, big=None):
    """누계 행 -> {(회계연도, 분기): {부문: 그 분기 매출}}."""
    ys = {}
    for fy, q, nm, e, rev, opi, dt, vb in rows:
        if rev is None:
            continue
        ys.setdefault(int(fy), {}).setdefault(int(q), {})[_jp_plain(nm)] = (float(rev), _jp_plain(e or ""))
    ann = {}
    for fy, nm, rev, _opi in annual:
        if rev is not None:
            ann.setdefault(int(fy), {})[_jp_plain(nm)] = float(rev)
    # 연도마다 따로 묶은 다음 **연도끼리 잇는다.** 대표 이름이 그 해의 마지막
    # 분기 표기라 해가 바뀌면 갈린다 — 아식스는 2023년까지 3분기 표기(その他)가
    # 대표였다가 2024년부터 2분기 표기(Other Region)가 대표가 된다. 안 이으면
    # 같은 부문이 두 줄로 서고 각각 반쪽만 찬다.
    per_year, members, clus_en = {}, {}, {}
    for fy, qmap in ys.items():
        rep = jp_hist_merge(qmap)
        cum = {}
        for q in sorted(qmap):
            for nm, (rev, _e) in qmap[q].items():
                cum.setdefault(rep[nm], {})[q] = rev
        per_year[fy] = cum
        for nm, r in rep.items():
            members.setdefault((fy, r), set()).add(nm)
            # 영문명을 군집에 매달아 둔다. `seg_key` 는 일본어를 통째로 지우므로
            # (`東南・南アジア地域` -> 빈 문자열) 원문만으로는 해를 못 잇는다.
            e = next((x[1] for q in qmap for x in [(nm, qmap[q].get(nm, (0, ""))[1])]
                      if x[1]), "")
            if e and not clus_en.get((fy, r)):
                clus_en[(fy, r)] = e
    link = jp_hist_link(per_year, clus_en)

    out, need = {}, {}
    for fy, cum in per_year.items():
        bad = _jp_bad_quarters(cum)
        for nm, d in cum.items():
            show = link.get((fy, nm), nm)
            for q in sorted(d):
                val = d[q] if q == 1 else (
                    None if d.get(q - 1) is None else d[q] - d[q - 1])
                if val is not None and q not in bad:
                    out.setdefault((fy, q), {})[show] = val
            if 3 not in d or 4 in d:
                continue
            # 결산 분기 = 연간 − 3분기 누계. 연간 쪽 이름은 **이 부문에 속한
            # 이름 중 하나여야** 한다 — 닮은 이름으로 아무거나 집으면 엉뚱한
            # 부문의 연간값이 들어와 그 칸만 열 배로 솟는다(아식스 4Q23).
            mine = sorted(members.get((fy, nm), {nm}), key=lambda x: (x != nm, x))   # 집합 차례로 돌면 빌드마다 값이 바뀐다
            # seg_key 는 가나·한자를 통째로 지운다 — 빈 열쇠로 맞추면 일본어 부문이 전부
            # 첫 연간 줄과 짝이 되어 4분기가 통째로 버려졌다(도쿄전력 9501, 10/29).
            keys = {seg_key(x) for x in mine} - {""}
            ann_y = ann.get(fy, {})
            tot = next((ann_y[x] for x in mine if x in ann_y), None)
            if tot is None:
                for k, vv in ann_y.items():
                    if seg_key(k) and seg_key(k) in keys:
                        tot = vv
                        break
            # 결산 분기가 9개월 누계보다 클 수는 없다. 넘으면 잘못 짝지은 것이다.
            # 다만 공사·부동산처럼 결산 분기에 몰리는 부문은 정말 넘는다 — 연간 이름이 똑같으면 받아 두고, 부르는 쪽이
            # 그 분기의 합을 총매출과 1.5% 안으로 다시 본다(한 부문 때문에 결산 분기가 통째로 비던 곳 39곳 58분기, 12/24).
            wide = big is not None and tot is not None and tot > d[3] * 2 and d[3] > 0 and any(x in ann_y for x in mine)
            if wide:
                big.add((fy, 4))
            if wide or tot is not None and d[3] < tot <= d[3] * 2:
                out.setdefault((fy, 4), {})[show] = tot - d[3]
                need.setdefault(fy, set()).add(show)

    # **이름으로 못 짝지은 부문은 값으로 짝짓는다**(회원님 11/01: "비어 있으면 안 된다"). 연간 표와 분기 표의 이름이
    # 다른 회사가 흔하다(일본어/영어·표기 차이). 그 해에 아직 짝이 없는 연간 줄 가운데 '연간 ÷ 9개월 누계'가
    # 1.15~1.6 (결산 분기가 앞 세 분기 평균의 0.45~1.8배)인 것이 **딱 하나**이고, 그 연간 줄도 이 부문 하나에만
    # 맞을 때만 쓴다. 둘 이상이 맞으면 어느 것인지 모르므로 안 쓴다.
    for fy, cum in per_year.items():
        ann_y = ann.get(fy, {})
        if not ann_y:
            continue
        done4 = out.get((fy, 4), {})
        used = set()
        for nm, d in cum.items():
            mine = sorted(members.get((fy, nm), {nm}), key=lambda x: (x != nm, x))   # 집합 차례로 돌면 빌드마다 값이 바뀐다
            used |= {x for x in ann_y if x in mine or (seg_key(x) and seg_key(x) in {seg_key(m) for m in mine})}
        left = {k: v for k, v in ann_y.items() if k not in used}
        miss = {link.get((fy, nm), nm): d[3] for nm, d in cum.items()
                if 3 in d and 4 not in d and link.get((fy, nm), nm) not in done4 and d[3] > 0}
        cand = {m: [k for k, v in left.items() if 1.15 <= v / d3 <= 1.6] for m, d3 in miss.items()}
        for m, ks in cand.items():
            if len(ks) == 1 and sum(ks[0] in o for o in cand.values()) == 1:
                out.setdefault((fy, 4), {})[m] = left[ks[0]] - miss[m]
                need.setdefault(fy, set()).add(m)

    # **반쪽짜리 결산 분기는 통째로 뺀다.** 연간 쪽 부문 이름이 분기 쪽과
    # 달라 몇 개만 짝이 맞는 일이 흔한데(아식스는 여섯 중 셋이었다), 그대로
    # 두면 그 칸만 막대가 반토막 나 매출이 준 것처럼 보인다. 3분기에 값이
    # 있던 부문이 **전부** 살아났을 때만 싣는다.
    for fy, got in need.items():
        want = {n for n in out.get((fy, 3), {})}
        if want and not want <= got:
            out.pop((fy, 4), None)
    return out


def jp_hist_link(per_year, clus_en=None):
    """해가 바뀌며 표기가 달라진 같은 부문을 잇는다 -> {(연도, 대표): 보일 이름}.

    잇는 잣대는 **이름이 닮았는가**다. 값으로 이으면 사업이 커진 해에 어긋난다.
    이은 사슬의 이름은 **가장 최근 해의 표기**를 쓴다 — 그게 지금 쓰는 말이다.
    """
    years = sorted(per_year)
    clus_en = clus_en or {}
    key = lambda y, n: seg_key(clus_en.get((y, n)) or n) or seg_key(n) or n
    nxt = {}
    for y0, y1 in zip(years, years[1:]):
        a, b = list(per_year[y0]), list(per_year[y1])
        taken = set()
        for nm in a:                       # 똑같은 이름부터
            if nm in per_year[y1]:
                nxt[(y0, nm)] = nm
                taken.add(nm)
        cand = []
        for nm in a:
            if (y0, nm) in nxt:
                continue
            for other in b:
                if other in taken:
                    continue
                cand.append((SequenceMatcher(None, key(y0, nm),
                                             key(y1, other)).ratio(), nm, other))
        for r, nm, other in sorted(cand, reverse=True):
            if r < 0.55:
                break
            if (y0, nm) in nxt or other in taken:
                continue
            nxt[(y0, nm)] = other
            taken.add(other)
    show = {}
    for y in reversed(years):
        for nm in per_year[y]:
            here = nxt.get((y, nm))
            show[(y, nm)] = show.get((y + 1, here), here) if here else nm
    return show


def jp_hist_endmon(per, fin):
    """결산기말 달을 우리 총매출과 맞춰 고른다. (달, 중앙오차)."""
    best, hits = None, {}
    for m in (3, 12, 6, 9, 1, 2, 4, 5, 7, 8, 10, 11):
        errs = []
        for (fy, q), row in per.items():
            f = fin.get(jp_hist_end(fy, q, m))
            tot = sum(row.values())
            if f and f > 0 and tot > 0:
                errs.append(abs(tot - f) / f)
        if len(errs) < 3:
            continue
        hits[m] = sum(e <= .005 for e in errs)
        cand = (sorted(errs)[len(errs) // 2], -len(errs), m)
        if best is None or cand < best:
            best = cand
    # 소계가 섞였거나 이름이 빠진 해가 절반을 넘으면 가운데값은 나빠도 **달은 분명하다** — 닛신오일리오 2602 는 19분기가
    # 원 단위까지 맞는데 뒤쪽 20분기에 소계가 섞여 회사가 통째로 버려졌다(12/24). 안 맞는 칸은 부르는 쪽이 따로 뺀다.
    if best and best[0] > JP_HIST_MAX_ERR:
        top = max(hits, key=hits.get)
        if hits[top] >= 6 and all(h * 3 <= hits[top] for m, h in hits.items() if m != top):
            return top, 0.0
    return (best[2], best[0]) if best else (None, None)


def _jp_two_months(per, fin, main):
    """결산월을 바꾼 회사라 한 달로는 반만 맞는다 — 해마다 나눠 대 보면(jp_hist_months) 0.5% 안으로 맞는 분기가 여덟 넘고 셋 중 하나를 넘나."""
    was = jp_hist_months(per, fin, main)
    if not was:
        return False
    ok = sum(1 for (fy, q), r in per.items() for f in [fin.get(jp_hist_end(fy, q, was.get(fy, main)))]
             if f and f > 0 and abs(sum(r.values()) / f - 1) <= .005)
    return ok >= 8 and ok * 3 >= len(per)


def jp_hist_months(per, fin, main):
    """결산월을 한 번 바꾼 회사의 {회계연도: 그해 결산월}. 안 바꿨으면 {}.

    이력은 (회계연도, 분기)만 준다. 한 달로 다 놓으면 바꾸기 전(후) 분기가 몇 달씩 밀리고, 매출이 고른 회사는
    10% 검산도 지나간다(스튜디오앨리스 12→2월 · 브라더식 45곳, 12/24). 그해 분기 합이 어느 달 자리의 총매출과
    1% 안으로 둘 넘게 맞고 3% 넘게 어긋나는 분기가 없으면 그해는 그 달이다. 그런 해가 한쪽 끝에 몰려 있고
    맞는 분기가 넷을 넘을 때만 믿는다 — 두 분기쯤은 우연히도 맞는다."""
    tot = {k: sum(r.values()) for k, r in per.items()}
    years = sorted({k[0] for k in per})

    def off(fy, m):
        return [abs(tot[(fy, q)] / fin[e] - 1) for q in (1, 2, 3, 4) if tot.get((fy, q), 0) > 0
                for e in [jp_hist_end(fy, q, m)] if (fin.get(e) or 0) > 0]

    seen = {}
    for fy in years:
        fit = {m: sum(x) / len(x) for m in range(1, 13) for x in [off(fy, m)] if sum(v <= .01 for v in x) >= 2 and max(x) <= .03}
        top = min(fit, key=fit.get, default=main)
        # 매출이 고른 해는 두 달이 다 맞는다 — 공시 숫자와 천 단위까지 같은 달이 따로 있으면 그 달이다(유글레나 9월 → 12월 결산: 2026년이
        # 9월로도 1% 안이라 '바꾼 뒤'가 끊겨 2022~26년 사업부가 한 분기씩 앞에 섰다, 12/24)
        if main in fit and not (fit[top] <= .001 and fit[main] >= .004):
            seen[fy] = main
        elif main in fit:
            seen[fy] = top
        elif len(fit) == 1:
            seen[fy] = next(iter(fit))
    best = {}
    for m in {x for x in seen.values() if x != main}:
        mine, rest = [y for y in seen if seen[y] == m], [y for y in seen if seen[y] == main]
        old = not rest or max(mine) < min(rest)
        if not old and min(mine) < max(rest):
            continue
        side = [y for y in years if (y <= max(mine) if old else y >= min(mine))]
        x = [v for y in side for v in off(y, m)]
        good = sum(v <= .01 for v in x)
        if good >= 4 and good >= .7 * len(x) and good > max(best.values(), default=(0, 0))[0]:
            best = {m: (good, side)}
    for m, (_good, side) in best.items():
        # 두 달의 증거 사이에 낀 해(바꾼 해)는 덜 어긋나는 쪽 — 못 가리면 지금 달 그대로
        old, got = side[0] == years[0], {y: m for y in side}
        for y in (sorted(set(years) - set(side)) if old else sorted(set(years) - set(side), reverse=True)):
            a, b = off(y, m), off(y, main)
            if y in seen or not a or b and sum(b) / len(b) <= sum(a) / len(a) or sum(a) / len(a) > .1:
                break
            got[y] = m
        return got
    return {}


def hk_fiscal_years():
    """홍콩 회사의 회계연도 — {코드: 종료일 → 회계연도(끝난 해, 끝난 달)}.

    이스트머니 원자료의 누계 기간(cum 의 "2025-04-01/2026-03-31")에서 읽는다. 회사가 적은 기간 그대로라 짐작이 아니다.
    결산월을 바꾼 회사가 있어 그 날짜가 든 한 해를 먼저 찾고, 아직 안 끝난 해만 가장 최근 결산월로 매긴다."""
    p = HERE / "data" / "financials_hk_em.json"
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError) as e:
        print(f"  ! financials_hk_em.json 읽기 실패(홍콩 회계연도): {e}")
        return {}
    out = {}
    for key, rec in raw.items():
        years = []
        for span in rec.get("cum") or {}:
            try:
                a, b = (date.fromisoformat(x) for x in span.split("/"))
            except ValueError:
                continue
            if 350 <= (b - a).days <= 380:
                years.append((b, a))
        if not years:
            continue
        years.sort(reverse=True)

        def fiscal(end, years=years):
            d = date.fromisoformat(end) - timedelta(days=10)      # 52·53주 결산이 다음 달로 며칠 넘어가도 제 달로
            for b, a in years:
                if a <= d <= b:
                    return b.year, b.month
            m = years[0][0].month
            return d.year + (d.month > m), m
        out[key.split(":")[-1]] = fiscal
    return out


SEG_HK_BAD = []
# 연말 비중표와 반기 비중표가 다른 기준인 회사 — 연간에서 상반기를 빼면 하반기가 거꾸로 튄다. 중국알루미늄 2600: 1차 알루미늄이 반기표 40 · 38%, 연말표
# 57% 라 2H25 가 74%(무역은 52 → 21 → 56%)로 선다. 12/24
SEG_HK_SKIP = {"02600"}


def hk_seg_records():
    """동화순 비중 스냅샷 -> 부문 금액 기록. {hk:코드: {axis, names, pts}}

    동화순(scrape_seg_hk.py)은 보고기간 **누계 기준의 부문 비중(%)**만 준다.
    절대 금액은 우리가 이미 가진 총매출에 곱해 만든다 — 회사가 공시한 두 값의
    곱이지 지어낸 값이 아니다.

    누계를 기간값으로 되돌리는 규칙:
      * 스냅샷 날짜를 총매출 점(FIN)의 종료일에 붙인다(20일 안).
      * 같은 회계연도의 누계 총매출을 만든다. **라벨의 연도(1H26)가 아니라 회사의 실제 회계연도로 묶는다**(12/24) —
        3월 결산은 4~9월이 첫 반기인데 라벨로는 둘째라 사업부 금액이 틀렸다(왕왕 쌀과자 2026-09 1,308M ← 1,953M).
        합은 총매출과 늘 맞아서 검산이 못 잡는다.
      * 그 회계연도 **첫 기간**의 스냅샷이면 비중 × 누계가 곧 그 기간 값이다.
      * 아니면 앞 스냅샷과의 차 — 연간 누계×연간 비중 − 상반기 누계×상반기 비중.
        **앞 기간 스냅샷이 없으면 그 기간은 버린다.** 두 기간에 걸친 값을 한
        기간 칸에 앉히면 막대가 거짓말을 한다.
      * 차가 음수로 크게 나오는 부문(기중 개편)은 그 칸을 비운다.
    """
    p = HERE / "data" / "segments_hk.json"
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError) as e:
        print(f"  ! segments_hk.json 읽기 실패: {e}")
        return {}

    out = {}
    years = hk_fiscal_years()
    for code, rec in raw.items():
        snaps = rec.get("snaps") or {}
        if len(snaps) < 2 or code not in years or code in SEG_HK_SKIP:                   # 회계연도를 모르면 누계를 못 푼다 — 지어내지 않는다
            continue
        fin = FIN.get("hk:" + code)
        pts_fin = (fin or {}).get("points") or []
        if not pts_fin:
            continue

        # 총매출 점: (종료일, 값, 회계연도, 그 해의 몇째 달까지). 회계연도는 그 회사 결산 달로 가른다 — 이름의 연도로 묶었더니 3월 결산 회사의
        # 4~9월 누계에서 앞 해 10~3월 반기를 뺐다(저우다푸 1929 · 보시덩 3998: 공시와 평균 8% · 최대 24% 어긋남 → 고친 뒤 0.0%, 12/24).
        fpts = []
        have = fold_fake_quarters(dedup_points(pts_fin))
        # 매출이 0 이었다고 공시한 기간(라이카바이오 2105 1H25)은 소스에 칸이 없다 — 누계를 셀 때는 0 으로 있는 것이다
        have += [{"end": e, "rev": 0} for e in HK_ZERO.get("hk:" + code, ()) if all(q.get("end", "")[:7] != e[:7] for q in have)]
        for q in have:
            if q.get("end") and q.get("rev") is not None:
                d = date.fromisoformat(q["end"]) - timedelta(days=10)      # 52주 회사·'1월 1일 끝'으로 온 점(하얼빈전기 1133)도 제 달로
                fy, fm = years[code](q["end"])                              # 결산월을 바꾼 회사도 그 해의 결산 달로
                fpts.append((q["end"], float(q["rev"]), fy, (d.month - fm - 1) % 12 + 1))
        fpts.sort()
        if len(fpts) < 2:
            continue
        gaps = sorted((date.fromisoformat(y[0]) - date.fromisoformat(x[0])).days for x, y in zip(fpts, fpts[1:]))
        step = 3 if gaps[len(gaps) // 2] <= 120 else 6

        def near(snap_day):
            sd = date.fromisoformat(snap_day)
            best = None
            for i, fp in enumerate(fpts):
                gap = abs((date.fromisoformat(fp[0]) - sd).days)
                if gap <= SEG_HK_SNAP and (best is None or gap < best[0]):
                    best = (gap, i)
            return best[1] if best else None

        # 스냅샷마다: 그 기간까지의 회계연도 누계 총매출 × 비중 = 누계 부문값. 그 해 앞 기간이 하나라도 비면 누계를 모른다.
        cums = {}                            # fin 색인 -> {부문: 누계값}
        for day, mix in snaps.items():
            # 들여쓴 줄('&nbsp; &nbsp; (IT服务)')은 **바로 위 부문의 세부 내역**이다 — 같이 쌓으면 두 번 센다(12/24, 62곳).
            # 빼고도 합이 100% 일 때만 뺀다. 위 부문 없이 세부만 온 스냅샷은 그대로 둔다.
            top = [x for x in mix if not x[0].startswith("&nbsp;")]
            if 97 <= sum(pct for _n, pct in top) <= 103:
                mix = top
            mix = [(unescape(n).strip(), pct) for n, pct in mix]
            i = near(day)
            ix = [j for j in range((-1 if i is None else i) + 1) if fpts[j][2] == fpts[i][2]]
            if ix and len(ix) * step == fpts[i][3]:
                cums[i] = {n: pct / 100.0 * sum(fpts[j][1] for j in ix) for n, pct in mix}

        # 분기 회사라도 부문은 반기 보고서에만 싣는 곳이 많다(A+H — 쯔진골드·에어차이나 …). 석 달짜리가 두 칸이 안 되면 여섯 달짜리로.
        for span in ((3, 6) if step == 3 else (6,)):
            rows = {}                        # fin 색인 -> {부문: 기간값}
            for i, seg_cum in sorted(cums.items()):
                k = i - span // step
                if fpts[i][3] % span:
                    continue
                if not any(fpts[j][1] for j in range(k + 1) if fpts[j][2] == fpts[i][2]):
                    vals = dict(seg_cum)     # 그 해의 첫 기간(앞 기간 매출이 0 인 해도)
                elif k in cums and fpts[k][2] == fpts[i][2] and fpts[k][3] == fpts[i][3] - span:
                    vals = {n: (v - cums[k].get(n, 0.0) if v - cums[k].get(n, 0.0) > 0 else None) for n, v in seg_cum.items()}
                else:
                    continue                 # 앞 기간 스냅샷이 없다. 지어내지 않는다.
                # 상반기와 연간의 부문 이름이 바뀌면 뺄 것이 없어 한 해 값이 하반기 칸에 앉는다(안둥오일 3337 2H25 가 총매출의 1.9배 · 1697 은
                # 6.2배, 12/24). 비중 합은 늘 100% 라 제대로 뺐으면 합이 그 기간 총매출이다 — 10% 넘게 다르면 그 칸은 모르는 것이다.
                rev = sum(fp[1] for fp in fpts[k + 1:i + 1])
                if not rev or abs(sum(v for v in vals.values() if v) / rev - 1) > 0.1:
                    SEG_HK_BAD.append(f"hk:{code} {fpts[i][0]}")
                    continue
                rows[i] = vals
            if len(rows) >= 2:
                break
        halves = [{"end": y[0], "rev": x[1] + y[1]} for x, y in zip(fpts, fpts[1:]) if y[3] % 6 == 0 and y[2] == x[2] and y[3] - x[3] == 3]
        if len(rows) < 2 or span > step and len(halves) < 3:
            continue

        names = []
        for i in sorted(rows):
            for n in rows[i]:
                if n not in names:
                    names.append(n)
        last = rows[max(rows)]
        names.sort(key=lambda n: -(last.get(n) or 0))
        pts = [[fpts[i][0]] + [rows[i].get(n) for n in names] for i in sorted(rows)]
        out["hk:" + code] = {"axis": "사업부문", "names": names, "pts": pts}
        if span > step:                      # 분기 회사의 반기 부문 — 견줄 총매출도 반기로(pack_seg)
            out["hk:" + code]["half_fin"] = {"freq": "H", "points": halves}
        elif span == 3:
            out["hk:" + code]["fpiq"] = 1    # 석 달 값인 것이 확실하다 — 1Q25·1Q26·2Q26 처럼 띄엄띄엄 와도 연간·반기로 오해하지 않게(pack_seg)
    return out


def prepend_old(base, old):
    """이름이 하나도 안 겹치는 옛 기록(개편 전 기준·다른 축)을 **뼈대가 시작하기 전 분기에만** 앞에 붙인다(11/02).
    화면 segChart 가 '지금 기준 / 옛 기준' 두 그림으로 가르므로 섞여 보이지 않는다. 겹치는 기간에는 손대지 않는다."""
    bp = [r for r in base.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))]
    if not bp:
        return 0
    first = date.fromisoformat(min(r[0] for r in bp))
    early = [r for r in old.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))
             and (first - date.fromisoformat(r[0])).days > 20 and any(x for x in r[1:])]
    if len(early) < 2:
        return 0
    bn, on = list(base["names"]), list(old["names"])
    names = bn + [n for n in on if n not in bn]
    ix = {n: names.index(n) for n in on}
    rows = []
    for r in early:
        row = [r[0]] + [None] * len(names)
        for j, n in enumerate(on):
            if j + 1 < len(r) and r[j + 1] is not None:
                row[ix[n] + 1] = r[j + 1]
        rows.append(row)
    base["names"] = names
    base["pts"] = sorted(rows + [list(r) + [None] * (len(names) + 1 - len(r)) for r in base["pts"]], key=lambda r: str(r[0]))
    return len(rows)


AXIS_CLASH = {}          # 지역 축과 사업부 축이 부딪쳐 사업부 그림에서 뺀 지역 기록(load_seg) — load_geo 가 지역 그림에 쓴다
def _clash_geo(key, v):
    """사업부 자리에 실린 지역 기록을 지역 그림 몫으로 모은다(긴 쪽이 뼈대)."""
    old = AXIS_CLASH.get(key)
    v = dict(v, axis="지역", names=list(v["names"]), pts=[list(r) for r in v.get("pts") or []])
    if not old:
        AXIS_CLASH[key] = v
    elif len(v["pts"]) > len(old.get("pts") or []):
        splice(v, dict(old, axis="지역"))
        AXIS_CLASH[key] = v
    else:
        splice(old, v)


def _is_geo(rec):
    """지역 축 기록인가(축 표시가 '지역'). 이름만으로 가르는 판도 시험했으나(12/14) 'US·Non Us' 를 품목 줄과 함께 가진 회사(IRMD)에서
    품목이 통째로 빠지는 등 곁가지 손실이 커서 쓰지 않는다."""
    return bool(rec) and rec.get("axis") == "지역"


def _company_rows(k, rec, raws, by_en):
    """같은 분기에 자료마다 값이 다르면 **회사가 석 달 값으로 낸 표(결산단신 첨부)** 를 쓴다 — 전년 분기는 지금 나눔으로 고쳐 싣는다.
    EDINET 이력은 누계끼리 뺀 값이라 해 중간에 나눔이 바뀌면 합은 맞고 부문 값만 어긋난다(1951 엑시오 3Q25: 통신 560 ↔ 회사 표 626억).
    그 줄의 합이 총매출과 0.5% 안일 때만. 이름이 이 기록의 칸에 다 앉지 않으면, 지금 줄이 총매출과 안 맞을 때만 새 칸을 만들어 넣는다."""
    names, ends = rec["names"], [(date.fromisoformat(p["end"]), p["rev"]) for p in (FIN.get(k) or {}).get("points") or []
                                 if p.get("end") and (p.get("rev") or 0) > 0]

    def off(vals, e):
        d = date.fromisoformat(e)
        rv = next((v for x, v in ends if abs((x - d).days) <= 10), None)
        return abs(sum(v for v in vals if v) / rv - 1) if rv else None
    def by_name(n):
        n = by_en.get(seg_key(n), n)
        i = next((i for i, x in enumerate(names) if x == n), None)
        return i if i is not None else next((i for i, x in enumerate(names) if seg_key(x) and seg_key(x) == seg_key(n)), None)
    # 출처마다 이름 적는 법이 달라(「Plastic Chemicals Division」 ↔ 合成樹脂) 같은 사업부가 두 줄로 갈라졌다(12/24, 100곳 남짓) —
    # 두 자료에 다 있는 분기에서 값이 같은 칸이 둘 이상이고 견준 분기의 반을 넘으면 같은 사업부다.
    was, vote, met = {str(r[0]): list(r[1:]) for r in rec["pts"]}, {}, Counter()
    for raw in raws:
        for t in raw.get("pts") or []:
            r = was.get(str(t[0])) or []
            for n, v in zip(raw.get("names") or [], t[1:]):
                if v and sum(1 for x in r if x) >= 2:
                    met[n] += 1
                    hit = [i for i, x in enumerate(r) if x and abs(x - v) <= max(1.1e6, .002 * abs(v))]
                    if len(hit) == 1:
                        vote.setdefault(n, Counter())[hit[0]] += 1
    by_val = {n: c.most_common(1)[0][0] for n, c in vote.items() if c.most_common(1)[0][1] >= max(2, met[n] / 2)}
    by_val = {n: i for n, i in by_val.items() if sum(1 for j in by_val.values() if j == i) == 1}
    seen = set()
    for raw in raws:
        for t in raw.get("pts") or []:
            e = str(t[0])
            got = [(n, v) for n, v in zip(raw.get("names") or [], t[1:]) if v]
            if e in seen or len(got) < 2 or not re.match(r"\d{4}-\d\d-\d\d$", e):
                continue
            o = off([v for _, v in got], e)
            if o is None or o > .005:
                continue
            seen.add(e)
            r = next((x for x in rec["pts"] if str(x[0]) == e), None)
            ro = off(r[1:], e) if r and sum(1 for v in r[1:] if v) >= 2 else None
            at = [by_name(n) for n, _ in got]
            for j, (n, _) in enumerate(got):                       # 이름으로 못 찾으면 값으로 — 이 줄의 다른 이름이 이미 앉은 칸은 빼고
                if at[j] is None and n in by_val and by_val[n] not in at:
                    at[j] = by_val[n]
            if None in at and ro is not None and ro <= .01:
                continue
            if len({i for i in at if i is not None}) < sum(i is not None for i in at):
                continue
            for j, i in enumerate(at):
                if i is None:
                    names.append(got[j][0])
                    at[j] = len(names) - 1
                    for x in rec["pts"]:
                        x.append(None)
            new = [None] * len(names)
            for i, (_, v) in zip(at, got):
                new[i] = v
            if r is None:
                rec["pts"].append([e] + new)
            elif any(abs((a or 0) - (b or 0)) > max(2.1e6, .005 * abs(b or 0)) for a, b in zip(new, r[1:] + [None] * len(names))):
                r[1:] = new
    rec["pts"].sort(key=lambda x: str(x[0]))


def load_seg():
    """사업부별 매출. 두 곳에서 온다. 열쇠는 미국 코드라 'us:' 를 붙여 맞춘다.

    | 파일 | 소스 | 성격 |
    |---|---|---|
    | `segments_sec.json` | SEC 분기 벌크 | zip 하나로 **미국 전 종목**. 최근 한두 분기가 빈다 |
    | `segments_jp.json` | TDnet 결산단신 첨부 | 일본. 실적 수치를 받는 그 zip 에서 같이 뽑는다 |
    | `segments.json` | stockanalysis | 미국. 종목마다 요청 한 번. 이름이 곱고 최근 분기까지 온다 |

    미국이 둘 다 있으면 **stockanalysis 를 쓴다.** 이름이 사람이 쓴 것이고
    ('Intelligent Cloud' 대 'IntelligentCloud'), 벌크가 아직 안 실은 최근
    분기까지 들어 있다. 벌크는 나머지 수천 종목을 메운다 — 그쪽이 없던 시절에는
    1,350종목을 두드려 223종목밖에 못 얻었다.
    """
    out = {}
    # **미국 상장 외국 기업은 10-Q 를 안 낸다.** 그래서 벌크·분기색인이 못 잡고
    # 아메르스포츠·ARM·HSBC 의 부문이 통째로 비었다. segments_fpi.json 이
    # 20-F·6-K 의 인라인 XBRL 에서 그 자리를 메운다(scrape_seg_fpi.py).
    # **옛 분기 이력(XBRL 한 번에 · scrape_seg_hist_us.py)이 맨 앞**이다 — 회사의 모든 10-Q·10-K 를 읽은 것이라 벌크보다 길고
    # 정확하다(벌크는 테슬라가 2Q23 에서 끊기고 1분기 칸 두 부문이 뒤바뀌어 있었다). '긴 쪽이 뼈대' 규칙이 그대로 고른다.
    # segments_sec_keep.json — SEC 티커 목록에서 빠진(합병·상장폐지) 회사 38곳의 옛 기록. 벌크를 처음부터 다시 훑으면 CIK 를 못 찾아 사라진다(12/24).
    for name in ("segments_sec_keep.json", "segments_sec.json", "segments_jp.json", "segments_fpi.json",
                 "segments.json"):                        # 뒤엣것이 이긴다(짧으면 빈 분기만 잇는다)
        p = HERE / "data" / name
        if not p.exists():
            continue
        try:
            got = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
        except (ValueError, OSError) as e:
            print(f"  ! {name} 읽기 실패: {e}")
            continue
        n = 0
        for k, v in got.items():
            if not v.get("names"):
                continue
            key = k if ":" in k else "us:" + k
            old = out.get(key)
            # **지역 축과 사업부·제품 축은 잇지 않는다**(힘스 12/14 — 벌크는 미국/비미국, stockanalysis 는 온라인/도매인데
            # 온라인≈미국 값이 0.5% 안으로 같아 splice 가 한 줄로 짝지어, 그림에 온라인·도매·미국·비미국이 섞였다).
            # 사업부·제품 쪽을 남기고 지역 쪽은 버린다(지역은 지역 그림이 따로 맡는다).
            if old and _is_geo(old) != _is_geo(v):
                if _is_geo(old):
                    out[key] = v
                _clash_geo(key, old if _is_geo(old) else v)
                n += 1
                continue
            # **긴 쪽이 뼈대다.** stockanalysis(segments.json)가 뒤에 와서 SEC 벌크를 통째로 갈아치우면
            # 1Q18 부터 받아 둔 이력이 그쪽 길이(몇 분기)로 줄어든다. 더 긴 쪽에 짧은 쪽의 빈 분기만 잇는다.
            if old and len(old.get("pts") or []) > len(v.get("pts") or []):
                splice(old, dict(v, axis=old.get("axis")))
                n += 1
                continue
            if old:
                splice(v, dict(old, axis=v.get("axis")))
            out[key] = v
            n += 1
        print(f"  {name}: {n:,}종목")

    # 벌크는 **접수된 분기 기준**이라 구조적으로 두 분기쯤 늦는다. 실제로 재보니
    # 부문 자료가 있는 1,600종목 중 61%가 두 분기 뒤졌다 — 총매출은 2Q26 까지
    # 그려지는데 부문 막대는 4Q25 에서 끊겼다. `scrape_seg_edgar.py` 가 그 구간을
    # 제출 서류에서 직접 받아 오므로, 여기서 **뒤쪽만 이어 붙인다.**
    # 통째로 갈아치우지 않는 이유는 서류 몇 장으로는 몇 년치가 안 나오기 때문이다.
    fresh = HERE / "data" / "segments_edgar.json"
    if fresh.exists():
        try:
            got = json.loads(fresh.read_text(encoding="utf-8")).get("stocks", {})
        except (ValueError, OSError) as e:
            print(f"  ! segments_edgar.json 읽기 실패: {e}")
            got = {}
        added = new = 0
        for k, v in got.items():
            key = k if ":" in k else "us:" + k
            base = out.get(key)
            if base is None:
                if v.get("names"):
                    out[key] = v
                    new += 1
                continue
            if _one_line(base) and not _one_line(v) and len(v.get("pts") or []) >= 2 and _sums_to_rev(key, v):
                out[key] = v                                  # LLY: 벌크는 'Reportable' 한 줄(=총매출)뿐, 10-Q 엔 제품별이 있다
                new += 1
                continue
            if _is_geo(v) and not _is_geo(base):           # 사업부 그림에 지역 줄을 잇지 않는다 — 지역 그림 몫으로 모은다(12/14)
                _clash_geo(key, v)
                continue
            n_add = splice(base, v)
            added += bool(n_add)
        print(f"  segments_edgar.json: 최근 분기를 이어 붙인 종목 {added:,}"
              f" · 새로 생긴 종목 {new:,}")

    # **옛 분기 이력(scrape_seg_hist_us/jp — XBRL·JPX 보관소를 한 번에 읽은 것)은 빈 분기만 잇는다.** 뼈대로 세웠더니 축이 다른
    # 회사(홈디포: 이력은 제품 축, 벌크는 사업부 축)에서 최근 분기가 통째로 밀려났다(11/02). 없는 회사만 새로 싣는다.
    hn = hadd = hpre = 0
    for name in sorted(p.name for p in (HERE / "data").glob("segments_hist_*_s*.json")):
        try:
            got_h = json.loads((HERE / "data" / name).read_text(encoding="utf-8")).get("stocks") or {}
        except (ValueError, OSError):
            got_h = {}
        for k, v in got_h.items():
            if not v.get("names"):
                continue
            key = k if ":" in k else "us:" + k
            base = out.get(key)
            if base is None:
                out[key] = v
                hn += 1
            elif _is_geo(v) and not _is_geo(base):
                _clash_geo(key, v)
            elif splice(base, v):
                hadd += 1
            elif prepend_old(base, v):
                hpre += 1
    if hn or hadd or hpre:
        print(f"  옛 분기 이력: 이름이 다른 옛 기준을 앞에 붙인 종목 {hpre:,}")
    if hn or hadd:
        print(f"  옛 분기 이력(한 번에 읽은 것): 빈 분기를 이은 종목 {hadd:,} · 새로 생긴 종목 {hn:,}")

    # **발표 당일의 보도자료(8-K) 사업부 표**(scrape_seg_pr.py) — 10-Q 가 나오기 전 며칠~몇 주의 빈 칸을 메운다
    # (회원님 11/01: "구글 3분기 실적 나왔는데 브레이크다운이 없다"). 전년 같은 분기 값과 맞는 열만 읽었다.
    # 같은 분기가 이미 있으면(10-Q·벌크) 손대지 않는다 — splice 가 없는 칸만 채운다.
    prs = {}
    # 규칙 판독(segments_pr) 뒤에 AI 판독(segments_aipr — ai_seg.py, 검산 통과분만)을 잇는다. 같은 분기면 규칙 쪽이 먼저 앉는다.
    for nm_ in ("segments_pr.json", "segments_aipr.json"):
        try:
            for k_, v_ in json.loads((HERE / "data" / nm_).read_text(encoding="utf-8")).get("stocks", {}).items():
                if k_ in prs and prs[k_].get("names") == v_.get("names"):
                    have_ = {p_[0] for p_ in prs[k_]["pts"]}
                    prs[k_] = dict(prs[k_], pts=prs[k_]["pts"] + [p_ for p_ in v_.get("pts", []) if p_[0] not in have_])
                elif k_ not in prs:
                    prs[k_] = v_
        except (OSError, ValueError):
            pass
    pr_add = 0
    for k, v in prs.items():
        key = "us:" + k
        if out.get(key) and v.get("pts"):
            pr_add += bool(splice(out[key], v))
    if prs:
        print(f"  segments_pr.json(보도자료): 발표 분기를 채운 종목 {pr_add:,} / {len(prs):,}")

    # 일본 옛 분기 — EDINET DB. **이력이 뼈대고 TDnet 이 꼬리다.** TDnet 목록은
    # 한 달치뿐이라 부문 막대가 한두 칸이던 종목이 수십 칸이 된다(아식스 2 -> 42).
    # 이어 붙이기는 미국 쪽과 같은 `splice` 를 쓴다 — 같은 판단을 두 군데 적어
    # 두면 반드시 갈라진다.
    hist = jp_hist_records()
    grew = seeded = 0
    jp_raw = [json.loads(p.read_text(encoding="utf-8")) for p in
              [HERE / "data" / "segments_jp.json"] + sorted((HERE / "data").glob("segments_hist_jp_s*.json")) if p.exists()]
    for k, base in hist.items():
        tail = out.get(k)
        en = base.pop("en", {})
        raws = [v for j in jp_raw for v in [(j.get("stocks") or {}).get(k)] + list((j.get("more") or {}).get(k) or []) if v]
        by_en = {}
        if tail and en:
            # 영문명이 같은 일본어 이름이 둘 이상이면 어느 쪽인지 모른다 — 그런 열쇠는 쓰지 않는다.
            # 안 그러면 한 값이 여러 부문 칸에 복사된다(7774 3Q26 이 121/121/121 로 섰다, 10/30).
            cnt = Counter(seg_key(e) for e in en.values() if seg_key(e))
            by_en = {seg_key(e): ja for ja, e in en.items() if seg_key(e) and cnt[seg_key(e)] == 1}
            renamed = [by_en.get(seg_key(n), n) for n in tail.get("names") or []]
            if len(set(renamed)) == len(renamed):
                tail = dict(tail, names=renamed)
        if tail:
            # 꼬리를 못 붙였으면(이름이 안 맞거나 새로 낼 분기가 없으면) **긴
            # 쪽을 남긴다.** 무턱대고 이력으로 갈아치우면 TDnet 이 방금 받아 온
            # 최근 분기가 사라진다.
            keep_b, keep_t = json.loads(json.dumps(base)), json.loads(json.dumps(tail))
            if splice(base, tail):
                out[k] = base
                grew += 1
            else:
                # 이력 쪽으로 못 이었으면 **거꾸로** 해 본다 — 꼬리(최근 분기가 촘촘한 쪽)를 뼈대로 이력의 옛 분기를 잇는다.
                # 예전에는 길이만 보고 이력을 남겨 꼬리가 가진 분기(미쓰비시상사 2024 년 두 분기)가 사라졌다(11/05).
                t2 = json.loads(json.dumps(tail))
                splice(t2, base)
                if len(t2.get("pts") or []) >= len(base["pts"]):
                    out[k] = t2
                    grew += 1
                elif len(base["pts"]) > len(tail.get("pts") or []):
                    out[k] = base
                    grew += 1
            # **네 판(이력←꼬리 · 꼬리←이력 · 꼬리만 · 이력만) 가운데 부문 합이 총매출과 맞는 분기가 가장 많은 것**(12/24): 한쪽으로 한 칸만
            # 붙어도 그쪽을 써서, 38분기짜리 꼬리가 10분기짜리 이력에 밀려 사라졌다(6503 미쓰비시전기 · 7220 무사시정밀).
            SEG_CAND[k] = [keep_b, keep_t]
            now = _tight_rows(k, out[k])
            alt = json.loads(json.dumps(keep_t))
            splice(alt, keep_b)
            for rec2 in (alt, keep_t, keep_b):
                n2 = _tight_rows(k, rec2)
                if n2 > now:
                    out[k], now = rec2, n2
            out[k] = json.loads(json.dumps(out[k]))
            _company_rows(k, out[k], raws, by_en)
        else:
            out[k] = base
            SEG_CAND[k] = [json.loads(json.dumps(base))]
            seeded += 1
    if hist:
        print(f"  segments_jp_hist.json: 옛 분기를 앞에 붙인 종목 {grew:,}"
              f" · 새로 생긴 종목 {seeded:,}")

    # 홍콩 — 동화순 비중 × 우리 총매출. 다른 소스가 홍콩을 아예 못 주므로
    # 겹칠 일은 없지만, 있으면 그쪽(직접 금액)이 이긴다.
    hk = hk_seg_records()
    added_hk = 0
    for k, v in hk.items():
        if k not in out:
            out[k] = v
            added_hk += 1
    if hk:
        print(f"  segments_hk.json: 비중×총매출로 만든 홍콩 종목 {added_hk:,} · 부문 이름이 바뀌어 하반기를 못 빼는 칸 {len(SEG_HK_BAD)} 뺌")

    # 기준이 바뀐 회사는 **지금 쓰는 기준만** 남긴다. 이어 붙인 뒤에 걸어야
    # '최근 두 분기'가 실제 최근이 된다.
    cut = gone = 0
    for k in list(out):
        got = _pick_basis(k, out[k])
        if got is None:
            del out[k]; gone += 1
        elif got is not out[k]:
            out[k] = got; cut += 1
    if cut or gone:
        print(f"  기준이 바뀐 종목 {cut:,}: 옛 부문을 뺐다"
              + (f" · 남는 부문이 없어 뺀 종목 {gone:,}" if gone else ""))
    # **한 줄짜리는 사업부 그림이 아니다**(11/04 LLY: 'Reportable' 한 줄 = 총매출). 186곳이 그랬다 — 그림을 안 내야
    # 빈칸 메우기(AI)가 '사업부 없음'으로 보고 원문에서 다시 읽는다.
    one = [k for k in out if _one_line(out[k])]
    for k in one:
        del out[k]
    if one:
        print(f"  사업부가 한 줄뿐(=총매출)이라 그림을 안 내는 종목 {len(one):,}")
    print(f"  개편으로 새로 생긴 부문을 새 칸으로 이은 종목: {SPLICE_NEW[0]:,}")
    print(f"  새 기준 칸에서 옛 이름을 두 번 실렸을 때만 비운 판을 고른 종목: {SEG_SELECT[0]:,}")
    return out


def _sums_to_rev(key, rec):
    """마지막 칸의 부문 합이 그 분기 총매출의 0.97~1.1배일 때만 — LLY 10-Q 는 상위 줄(Cardiometabolic)과 그 아래
    제품(Mounjaro…)을 같이 실어 합이 총매출의 1.9배였다. 겹쳐 쌓으면 막대가 거짓말을 한다."""
    pts = [p for p in (FIN.get(key) or {}).get("points") or [] if p.get("end") and p.get("rev")]
    last = (rec.get("pts") or [[None]])[-1]
    if not pts or not re.match(r"\d{4}-\d\d-\d\d$", str(last[0])):
        return False
    d = date.fromisoformat(last[0])
    p = min(pts, key=lambda q: abs((date.fromisoformat(q["end"]) - d).days))
    if abs((date.fromisoformat(p["end"]) - d).days) > 20:
        return False
    return 0.97 <= sum(v for v in last[1:] if v) / p["rev"] <= 1.1


def _basis_fit(key, rec):
    """부문 합이 그 분기 총매출에서 얼마나 벗어나나(로그 차이의 중앙값). 대볼 총매출이 없으면 None."""
    import math
    pts = [p for p in (FIN.get(key) or {}).get("points") or [] if p.get("end") and p.get("rev")]
    if not rec or not pts:
        return None
    ends = [(date.fromisoformat(p["end"]), p["rev"]) for p in pts]
    errs = []
    for r in rec.get("pts") or []:
        if not re.match(r"\d{4}-\d\d-\d\d$", str(r[0])):
            continue
        d = date.fromisoformat(r[0])
        rv = next((v for e, v in ends if abs((e - d).days) <= 20), None)
        sm = sum(v for v in r[1:] if v)
        if rv and rv > 0 and sm > 0:
            errs.append(abs(math.log(sm / rv)))
    errs.sort()
    return errs[len(errs) // 2] if errs else None


def _pick_basis(key, rec):
    """옛 기준을 자르는 두 판(넉넉한 판 · 예전 판)을 다 만들어 **총매출에 더 맞는 쪽**을 고른다(11/05).
    넉넉한 판은 CAT 처럼 옛 기준과 나란히 있던 부문을 살리고, 예전 판은 로우스처럼 합계·세부 줄이 겹친 회사를 막는다."""
    raw = json.loads(json.dumps(rec))
    a = current_basis(rec, True)
    b = current_basis(json.loads(json.dumps(rec)), False)
    if a is None or b is None:
        best = a if b is None else b
    else:
        fa, fb = _basis_fit(key, a), _basis_fit(key, b)
        best = b if (fa is None or fb is None) else (a if fa < fb - 0.01 else b)
    # **새 기준 칸에서 옛 이름을 비우는 것은 같은 매출이 두 번 실렸을 때만**(selective) 판도 만들어, 총매출과 ±12% 안으로 맞는
    # 분기가 더 많을 때만 그 판을 쓴다(11/05 퀀타 2020~2023 전력 부문 · 반대로 포드·HPE 는 예전 판이 맞다).
    c = current_basis(json.loads(json.dumps(rec)), True, True)
    if best is not None and c is not None and _good_rows(key, c) > _good_rows(key, best):
        SEG_SELECT[0] += 1
        best = c
    # **자르기 전 판이 총매출과 더 많이 맞으면 자르지 않는다**(12/24): 줄마다 합이 매출과 같으면 두 번 실린 부문이 없다는 뜻이라 비울 것이
    # 없다. 쓰바키모토체인(6371)은 15분기에서 '모션컨트롤' 한 줄이 지워져 합이 91% 가 됐다 — 일본 82곳 410분기 · 미국 32곳 140분기.
    if best is not None and _tight_rows(key, raw) > _tight_rows(key, best):
        SEG_KEEP[0] += 1
        return raw
    return best


SEG_KEEP = [0]
SEG_CAND = {}          # 회사 -> 이어 붙이기 전의 판들. 한 칸이 매출과 안 맞거나 비면 seg_repair 가 여기 같은 분기 줄에서 고른다(12/24)


def _tight_rows(key, rec):
    """부문(둘 이상)의 합이 그 분기 총매출과 1.5% 안에서 맞는 분기 수."""
    ends = [(date.fromisoformat(p["end"]), p["rev"]) for p in (FIN.get(key) or {}).get("points") or [] if p.get("end") and p.get("rev")]
    n = 0
    for r in rec.get("pts") or []:
        vs = [v for v in r[1:] if v]
        if len(vs) < 2 or not re.match(r"\d{4}-\d\d-\d\d$", str(r[0])):
            continue
        d = date.fromisoformat(r[0])
        rv = next((v for e, v in ends if abs((e - d).days) <= 20), None)
        n += bool(rv and rv > 0 and abs(sum(vs) / rv - 1) <= .015)
    return n


SEG_SELECT = [0]


def _good_rows(key, rec):
    """부문 합이 그 분기 총매출의 0.88~1.12 배인 분기 수."""
    pts = [p for p in (FIN.get(key) or {}).get("points") or [] if p.get("end") and p.get("rev")]
    ends = [(date.fromisoformat(p["end"]), p["rev"]) for p in pts]
    n = 0
    for r in rec.get("pts") or []:
        if not re.match(r"\d{4}-\d\d-\d\d$", str(r[0])):
            continue
        d = date.fromisoformat(r[0])
        rv = next((v for e, v in ends if abs((e - d).days) <= 20), None)
        sm = sum(v for v in r[1:] if v and v > 0)
        if rv and rv > 0 and 0.88 <= sm / rv <= 1.12:
            n += 1
    return n


def _one_line(rec):
    """**한 번도** 두 부문 이상을 낸 적이 없다 — 쪼갠 것이 아니다(LLY 'Reportable'). 최근 몇 칸만 보면 GOOG 처럼
    다른 소스의 반쪽 칸이 꼬리에 붙은 멀쩡한 37분기가 통째로 갈려 나간다(11/04)."""
    pts = [r for r in (rec.get("pts") or []) if any(v for v in r[1:])]
    return bool(pts) and all(sum(1 for v in r[1:] if v) <= 1 for r in pts)


SEG_NORM = re.compile(r"[^a-z0-9]|and")
SEG_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def seg_key(name: str) -> str:
    """부문 이름을 맞춰 보는 열쇠. 대소문자·띄어쓰기·'and' 를 지운다.
    수집기 쪽 `norm_name` 과 같은 규칙이다 — 한쪽만 고치면 안 붙는다.

    **한자·가나가 든 이름은 이름 그대로(전각·반각만 맞춰) 쓴다**(12/24). 영문·숫자만 남기는 규칙은 일본어를 통째로 지워
    '食品'·'衣料品' 이 모두 빈 열쇠, 'ECサイト'·'EC支援' 이 모두 'ec' 가 됐다. 합이 맞는 조합을 고르는 단계(seg_repair)가 그 분기의
    부문을 전부 첫 줄에 덮어써 한 줄만 남겼고, 남은 한 줄은 합이 안 맞아 화면에서 그 분기가 통째로 빠졌다(이온큐슈 2Q25·3Q25)."""
    if SEG_CJK.search(name):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name)).lower()
    k = SEG_NORM.sub("", name.lower())
    return k[:-6] if k.endswith("member") and len(k) > 6 else k          # XBRL 꼬리말(…Member)은 이름이 아니다


SPLICE_NEW = [0]


def splice(base, fresh):
    """헌 기록 **뒤에** 새 기록의 최근 분기만 잇는다. 붙인 분기 수를 돌려준다.

    통째로 바꾸지 않는 이유가 둘이다.
      * 제출 서류 몇 장으로는 대여섯 분기밖에 안 나온다. 그걸로 갈아치우면
        3년치 막대가 반토막 난다.
      * 부문 이름이 소스마다 조금씩 다르다('Intelligent Cloud' 대
        'IntelligentCloud'). 열쇠로 맞춰 보고, **맞는 게 적으면 아예 안 붙인다** —
        다른 회사의 다른 축을 이어 붙이는 것이 제일 나쁘다.
    """
    if not base.get("names") or not fresh.get("names") or not fresh.get("pts"):
        return 0
    if base.get("axis") != fresh.get("axis"):
        return 0
    # 열쇠는 seg_key 인데, 일본어 이름은 seg_key 가 빈 문자열이 된다 — 빈 열쇠끼리 다 같은 부문으로 묶여
    # 한 값이 여러 칸에 복사됐다(7774 3Q26 = 121/121/121, 10/30). 이름이 그대로 같으면 먼저 그걸로,
    # 빈 열쇠로는 짝짓지 않는다.
    def sk(n):
        return seg_key(n) or ("\x00" + n)
    fi = {sk(n): i for i, n in enumerate(fresh["names"])}
    hit = [fi.get(sk(n)) for n in base["names"]]
    # **이름이 안 맞으면 값으로 짝짓는다**(11/05 미쓰비시상사: 같은 부문이 소스마다 '金属資源'·'Mineral Resources' 로 달라
    # 옛 이력의 2024 년 두 분기가 영영 안 붙었다). 겹치는 분기 둘 이상에서 0.5% 안으로 같고, 2% 넘게 어긋나는 분기가 없을 때만.
    if None in hit:
        def _rows(rec):
            return {str(r[0]): r for r in rec.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))}
        br, fr = _rows(base), _rows(fresh)
        common = sorted(set(br) & set(fr))
        taken = {h for h in hit if h is not None}
        for i, h in enumerate(hit):
            if h is not None or not common:
                continue
            cands = []
            for j in range(len(fresh["names"])):
                if j in taken:
                    continue
                ok = bad = 0
                for d in common:
                    a = br[d][i + 1] if i + 1 < len(br[d]) else None
                    b = fr[d][j + 1] if j + 1 < len(fr[d]) else None
                    if not a or not b:
                        continue
                    if abs(a / b - 1) <= 0.005:
                        ok += 1
                    elif abs(a / b - 1) > 0.02:
                        bad += 1
                # 한 분기가 틀린 소스(인텔 4Q23 벌크는 연간값이 섞였다)에 짝짓기가 통째로 막히지 않게, 맞는 분기가 넷 넘고
                # 틀린 분기가 맞는 것의 5분의 1 이하면 짝으로 본다(11/05 — 인텔 2022 네 분기가 이것 때문에 안 붙었다).
                if (ok >= 2 and not bad) or (ok >= 4 and bad * 5 <= ok):
                    cands.append(j)
            if len(cands) == 1:
                hit[i] = cands[0]
                taken.add(cands[0])
    # **잣대는 헌 기록의 이름 전부가 아니라 '지금 쓰는 것'이다.** 벌크 기록에는
    # 옛 이름이 같이 실려 있는 일이 흔해서(아이하트미디어는 같은 부문 셋이 옛
    # 이름으로도 들어 있어 여섯 줄이었다), 전부를 분모로 삼으면 멀쩡한 짝이
    # 5할로 떨어져 거절당한다. 마지막 분기에 값이 있는 이름만 센다.
    last_row = base["pts"][-1]
    liveb = [i for i in range(len(base["names"]))
             if i + 1 < len(last_row) and last_row[i + 1] is not None] or \
            list(range(len(base["names"])))
    cov = sum(hit[i] is not None for i in liveb)
    bk = {sk(n) for n in base["names"]}
    newborn = any(sk(n) not in bk for n in fresh["names"])
    # **반쪽짜리 꼬리는 붙이지 않는다.** 새 자료가 헌 기록의 부문 일부만 담고
    # 있으면, 이어 붙인 마지막 칸에서 나머지가 사라져 **막대가 뚝 떨어진다** —
    # 매출이 준 것처럼 보인다. 셈프라가 그랬다(넷 중 둘만 잡혔다).
    # 다만 **이름을 바꾼 경우**는 예외다. 그때는 덜 겹치는 게 당연하고
    # (콜게이트 'Pet Nutrition' -> 'Hills Pet Nutrition'), 뒤에서 current_basis 가
    # 정리한다. 하나도 안 겹치면 그건 이름 변경이 아니라 **다른 축**이다.
    tail_ok = cov == len(liveb) or (cov and newborn)      # 새 분기를 덧붙여도 되나(반쪽 칸 채우기는 이름이 같기만 하면 된다)
    if not any(h is not None for h in hit):
        return 0
    # 뒤만이 아니라 **가운데 빈 분기도** 채운다(회원님 11/01: "비어 있으면 안 된다"). 도요타는 EDINET 이력이
    # 2024-03 · 2024-12 를 갖고 2024-06 · 2024-09 가 비어 있었는데, '마지막 뒤만' 이으니 TDnet 이 가진 두 분기가
    # 영영 안 들어갔다. 종료일이 열흘 안이면 같은 분기로 본다(있는 칸은 건드리지 않는다).
    have = [date.fromisoformat(p[0]) for p in base["pts"] if re.match(r"\d{4}-\d\d-\d\d$", str(p[0]))]
    add = []
    patched = 0
    base_last = max(have) if have else date(1900, 1, 1)
    mapped = {h for h in hit if h is not None}
    newcols, used_new = [], [False]
    fresh_last = max((date.fromisoformat(r[0]) for r in fresh["pts"] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))),
                     default=date(1900, 1, 1))
    # 헌 기록이 거의 최근까지 오면(두 분기 안) 개편이 아니라 같은 부문의 다른 표기다(마이크론 CMBU = Cloud Memory) — 새 칸을 안 만든다
    # **헌 기록 끝 뒤에만 나타난 새 부문도 새 칸으로**(12/12 변호사닷컴 6027: EDINET 이력이 2026-06 까지, TDnet 이 2026-09 에
    # 'Legal Finance' 를 새로 실었는데 석 달 차이라 버려져, 그 분기 합이 매출의 86% → 칸 통째로 지워졌다). 별칭이 아님을 보이려고,
    # 헌 기록 끝 뒤 분기들에서 헌 기록의 살아 있는 부문이 **모두 값을 가질 때만**(빠진 부문의 다른 이름이 아니다).
    def _after_full(j):
        rows_ = [r for r in fresh["pts"] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))
                 and date.fromisoformat(r[0]) > base_last + timedelta(days=10) and j + 1 < len(r) and r[j + 1]]
        return rows_ and all(hit[i] is not None and hit[i] + 1 < len(r) and r[hit[i] + 1] is not None
                             for r in rows_ for i in liveb)
    if have and (fresh_last - base_last).days >= 60:
        far = (fresh_last - base_last).days >= 150
        for j, nm in enumerate(fresh["names"]):
            if j in mapped:
                continue
            ds = [date.fromisoformat(r[0]) for r in fresh["pts"] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))
                  and j + 1 < len(r) and r[j + 1]]
            if not ds or max(ds) <= base_last + timedelta(days=10):
                continue
            if (far and min(ds) >= base_last - timedelta(days=400)) or (min(ds) > base_last + timedelta(days=10) and _after_full(j)):
                newcols.append(j)
    for p in sorted(fresh["pts"]):
        try:
            d = date.fromisoformat(p[0])
        except (ValueError, TypeError):
            continue
        if any(abs((d - h).days) <= 10 for h in have):
            # **반쪽 칸은 채운다**(11/04). 벌크의 CAT 2018~2021 은 금융 부문 한 줄, COST 결산 분기는 회비 한 줄만 있어
            # '있는 칸'으로 쳐서 10-Q 를 다 읽은 이력이 들어와도 안 채웠다 — 그 칸들이 화면에서 통째로 빠졌다.
            # 비어 있는 부문 칸만 채우고(있는 값은 안 바꾼다), 채운 뒤 합이 원래의 1.4배를 넘을 때만(=정말 반쪽이었다).
            row = next(r for r in base["pts"] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))
                       and abs((date.fromisoformat(r[0]) - d).days) <= 10)
            fill = {}
            for bi, fi_ in enumerate(hit):
                if fi_ is None or fi_ + 1 >= len(p) or p[fi_ + 1] is None:
                    continue
                if bi + 1 >= len(row) or row[bi + 1] is None:
                    fill[bi + 1] = p[fi_ + 1]
            old_sum = sum(abs(v) for v in row[1:] if v)
            if fill and old_sum + sum(abs(v) for v in fill.values()) > 1.4 * old_sum:
                while len(row) < len(base["names"]) + 1:
                    row.append(None)
                for j, v in fill.items():
                    row[j] = v
                patched += 1
            continue
        if not tail_ok:
            continue
        # 열은 늘 **헌 기록의 이름 차례**를 따른다. 새 기록에 없는 부문은 빈칸이다.
        row_new = [p[0]] + [(p[i + 1] if i is not None and i + 1 < len(p) else None) for i in hit]
        # **개편으로 새로 생긴 부문은 칸을 새로 만들어 잇는다**(11/05 커티스라이트: 2020 까지 벌크의 옛 세 부문, 2021 부터
        # 이력의 새 세 부문 — 새 이름이 헌 칸에 안 맞는다고 다섯 해가 통째로 버려졌다. 이번 주 미국 빈칸의 큰 몫).
        # 헌 기록이 끝난 뒤의 칸이고, 그 이름이 새 기록에서도 헌 기록 끝 무렵(1년 안) 이후에 처음 나올 때만 — 처음부터
        # 이름만 다른 소스(stockanalysis 의 구글)를 새 기준으로 잘못 보고 옛 이력을 자르지 않게.
        if newcols and d > base_last + timedelta(days=10):
            ext = [p[j + 1] if j + 1 < len(p) else None for j in newcols]
            if any(ext):
                row_new = row_new + [None] * (len(base["names"]) + 1 - len(row_new)) + ext
                fs = sum(v for v in p[1:] if v and v > 0)
                if fs and sum(v for v in row_new[1:] if v and v > 0) >= 0.9 * fs:
                    add.append(row_new)
                    used_new[0] = True
                    continue
        # **반쪽 행은 붙이지 않는다**(11/04 GOOG: stockanalysis 는 부문 이름이 달라 클라우드 한 줄만 맞았고, 그 한 줄짜리
        # 칸이 최근 분기로 붙었다). 지금 쓰는 부문의 절반 이상이 차야 붙인다.
        if sum(1 for i in liveb if row_new[i + 1] is not None) * 2 < len(liveb):
            continue
        add.append(row_new)
    if not add:
        return patched
    if used_new[0]:
        n0 = len(base["names"])
        base["names"] = list(base["names"]) + [fresh["names"][j] for j in newcols]
        for r in base["pts"]:
            while len(r) < len(base["names"]) + 1:
                r.append(None)
        for r in add:
            if len(r) < len(base["names"]) + 1:            # 옛 칸만 있는 줄 — 새 칸을 빈칸으로
                r.extend([None] * (len(base["names"]) + 1 - len(r)))
        SPLICE_NEW[0] += 1
        del n0
    base["pts"] = sorted(base["pts"] + add, key=lambda r: str(r[0]))
    return len(add) + patched


SEG = load_seg()


def load_kpi(on_screen):
    """운영 지표 — 손으로 옮긴 것(kpi_hand.json) + 메타 광고 노출량·단가(adpq_us.json, 보도자료가 나오면 저절로 이어진다)."""
    out = {k: list(v) for k, v in _read_stocks("kpi_hand.json").get("stocks", {}).items() if k in on_screen}
    for t, rec in (_read_stocks("adpq_us.json").get("stocks") or {}).items():
        if "us:" + t in on_screen and rec.get("pts"):
            out.setdefault("us:" + t, []).append({k: v for k, v in rec.items() if k not in ("seen", "bad", "ts")})
    return out


# ── 지역별 매출 · 수주(수주고·수주잔고·RPO) ─────────────────────────────
# 회원님(11/02): "품목별 매출 Breakdown 처럼 지역별 매출, 그리고 수주·수주잔고·RPO 같은
# 지표도 — 숫자와 YoY 차트 둘 다." 사업부 그림과 **같은 그림·같은 규칙**을 쓴다
# (총매출과 대 보기 seg_fit, 기준 바뀜 current_basis, 이름 한글 seg_ko).
# 축을 섞지 않는다는 규칙은 그대로다 — 사업부 그림과 지역 그림이 각자 축 하나씩이다.
try:
    _SEG_HAND_AI = json.loads((HERE / "data" / "seg_hand_ai.json").read_text(encoding="utf-8")).get("stocks") or {}
except (OSError, ValueError):
    _SEG_HAND_AI = {}


def _seg_ai_join_renamed(stocks):
    """AI 가 공고마다 이름을 조금 달리 지어 같은 사업부가 두 줄로 갈린 것을 한 줄로(12/21 점검 — 타이거메드 '임상시험 관련 서비스 및
    실험실 서비스'(~2H19) ↔ '임상 관련 및 실험실 서비스'(1H20~)).
    잇는 조건(셋 다): 두 이름이 같은 기간에 함께 나온 적이 없고 · 하나가 끝난 바로 다음 기간에 다른 하나가 시작하고 ·
    이름 글자 둘씩 묶음이 절반 넘게 겹치고 · 이어지는 자리 값이 0.7~1.43배. 옛 이름을 새 이름으로 바꾼다."""
    def bg(n):
        t = re.sub(r"[\s·()（）/]", "", n)
        return {t[i:i + 2] for i in range(len(t) - 1)} or {t}
    n_join = 0
    for k, st in stocks.items():
        ps = sorted(st.get("periods") or [], key=lambda r: (r.get("months") or 0, r.get("end") or ""))
        for cad in {r.get("months") for r in ps}:
            seq = [r for r in ps if r.get("months") == cad]
            names = list(dict.fromkeys(n for r in seq for n in (r.get("v") or {})))
            idx = {n: [i for i, r in enumerate(seq) if (r.get("v") or {}).get(n) is not None] for n in names}
            for a in names:
                for b in names:
                    ia, ib = idx.get(a), idx.get(b)
                    if a == b or not ia or not ib or set(ia) & set(ib) or ia[-1] + 1 != ib[0]:
                        continue
                    # 그 자리에서 다른 줄도 같이 끝나면 사업부 기준이 통째로 바뀐 것(아심켐 2H23 상업화·임상 → 1H24 소분자 CDMO) — 화면의 기준 바뀜 처리에 맡긴다
                    if any(n != a and idx.get(n) and idx[n][-1] == ia[-1] and ia[-1] + 1 < len(seq) for n in names):
                        continue
                    x, y = bg(a), bg(b)
                    if len(x & y) / min(len(x), len(y)) < 0.5:
                        continue
                    va, vb = seq[ia[-1]]["v"][a], seq[ib[0]]["v"][b]
                    if not (va and vb and va > 0 and 0.7 <= vb / va <= 1.43):
                        continue
                    for i in ia:
                        seq[i]["v"][b] = seq[i]["v"].pop(a)
                    idx[b], idx[a] = sorted(ia + ib), []
                    if a in (st.get("names") or []):
                        st["names"] = [n for n in st["names"] if n != a]
                    n_join += 1
    if n_join:
        print(f"  AI 사업부: 이름만 바뀐 같은 줄을 이음 {n_join}곳")


_seg_ai_join_renamed(_SEG_HAND_AI)


_HAND_NEXT = None


def hand_next_join(rec):
    """손값 한 회사(data/seg_hand/*.json)에 **그 뒤 새 기간**을 잇는다 — data/hand_next.json(hand_next.py 가 새 공시에서 작년 숫자를
    열쇠로 읽은 것, AI 없음 12/24). 축(seg·geo·ord·sop)마다 손값의 마지막 기간보다 뒤의 것만 — 손값이 늘 이긴다. 자동 값의 끝날은 석 달씩
    셈한 날이라 52·53주 회사는 진짜 끝날과 며칠 어긋난다(AMD 9/26 뒤에 9/27) — 한 기간의 절반(분기 45일·반기 100일)은 지나야 새 기간이다."""
    global _HAND_NEXT
    if _HAND_NEXT is None:
        try:
            _HAND_NEXT = json.loads((HERE / "data" / "hand_next.json").read_text(encoding="utf-8")).get("stocks") or {}
        except (OSError, ValueError):
            _HAND_NEXT = {}
    for ax, m in (_HAND_NEXT.get(rec.get("key")) or {}).items():
        ps = (rec.get(ax) or {}).get("periods")
        if not ps:
            continue
        last = max(ps, key=lambda r: r.get("end") or "")
        d0, gap = date.fromisoformat(last["end"]), 100 if last.get("months") == 6 else 45
        ps += [r for r in m.get("periods") or [] if (date.fromisoformat(r["end"]) - d0).days > gap and r.get("months") == last.get("months")]
    return rec


def tail_next(out, ax):
    """손값 파일이 없는 회사의 그림(사업부 seg·지역 geo) 뒤에 hand_next.py 가 새 공시에서 작년 숫자를 열쇠로 읽은 기간을 붙인다(12/25 —
    hand_next.tail_recs 와 한 쌍). 지금 그림의 마지막 기간보다 뒤이고 이름이 모두 그림에 있을 때만 — 수집기가 따라오면 그쪽이 이긴다."""
    n, who = 0, set()
    for k, m in (_HAND_NEXT or {}).items():
        g, hand = out.get(k), (seg_hand_raw().get(k) or {}).get(ax) or {}
        ps = (m.get(ax) or {}).get("periods")
        if not g or not ps or not g.get("pts") or hand.get("periods"):
            continue
        ends = [(e, l) for l, e, _r in _fin_ends(k)]
        for r in ps:
            d = date.fromisoformat(r["end"])
            e, lab = min(ends, key=lambda x: abs((date.fromisoformat(x[0]) - d).days), default=(None, None))
            last = g["pts"][-1][0]
            if not e or abs((date.fromisoformat(e) - d).days) > 12 or lab[1] != last[1] or r.get("months") != (6 if last[1] == "H" else 3) \
                    or _lab_key(lab) <= _lab_key(last) or not set(r["v"]) <= set(g["names"]):
                continue
            if g is out[k]:
                g = out[k] = dict(g, pts=list(g["pts"]))
            g["pts"].append([lab] + [None if r["v"].get(x) is None or r["v"][x] < 0 else round(r["v"][x] * 1e6) for x in g["names"]])
            n += 1
            who.add(k)
    print(f"  뒤처진 {'지역' if ax == 'geo' else '사업부'} 그림을 새 공시로 이음: {len(who)}곳 {n}칸" + (" — " + " ".join(sorted(who)[:30]) if who else ""))


def _sparse_quarters(q, h):
    """분기 칸이 띄엄띄엄(제 구간의 70% 미만)하거나 옛 분기 몇 칸(넷 이하)뿐인데 반기 칸은 그만큼 있고 더 최근까지 오면 True —
    분기 두 칸이 온전한 반기 그림을 가리던 곳(중신건투 4Q24·4Q25 두 칸 ↔ 반기 17칸, 렌즈테크놀로지 1Q25·2Q25 ↔ 반기 9칸, 12/24)."""
    ix = [int(l[2:]) * 4 + int(l[0]) for l in q if l[1:2] == "Q"]
    hx = [int(l[2:]) * 4 + 2 * int(l[0]) for l in h if l[1:2] == "H"]
    if len(ix) < 2 or len(hx) < max(2, len(ix)):
        return False
    return len(ix) < 0.7 * (max(ix) - min(ix) + 1) or len(ix) <= 4 and max(hx) >= max(ix) + 2


def _geo_year():
    try:
        return json.loads((HERE / "data" / "geo_year.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _fin_ends(k):
    """화면 분기 [(이름, 끝날, 매출)] — 이름은 화면 것, 끝날은 자료 것(FIN). 매출이 없는 분기는 0."""
    ends = {}
    for e, lab in ((pack_fin(FIN[k], k).get("_e2l") or {}) if FIN.get(k) else {}).items():
        ends[lab] = e
    return [(p[0], ends[p[0]], p[1] or 0) for p in (FIN_PK.get(k) or {}).get("points") or [] if p[0] in ends]


def geo_pct_quarters(geo_out, on_screen):
    """지역 비중을 문장으로만 적는 회사(AMD — 「해외 매출 57%」)의 분기 지역 그림. 표로 된 분기 지역이 이미 있으면 손대지 않는다."""
    import scrape_geo_year as gy
    d, done = _geo_year(), []
    for t, pct in sorted((d.get("pct") or {}).items()):
        k = "us:" + t
        if k in on_screen and k not in geo_out and (FIN_PK.get(k) or {}).get("freq") == "Q" and t in gy.PCT:
            g = gy.quarters(t, (d.get("stocks") or {}).get(t), pct, _fin_ends(k))
            if g:
                geo_out[k] = dict(g, ax="지역", unitNote="회사가 밝힌 비중 × 매출")
                done.append(t)
    return done


def geo_year_out(seg, geo_out, on_screen, same=()):
    """분기에 지역을 안 내는 회사의 연간 지역 매출 — 미국 data/geo_year.json(scrape_geo_year.py), 일본·홍콩 data/geo_year_asia.json(scrape_geo_asia.py).
    분기 지역 그림이 살아 있으면 안 그린다.
    비중으로 만든 두 줄짜리 분기 그림(AMD 미국·해외)만은 연간에 나라가 더 자세하면 둘 다 둔다."""
    import scrape_geo_asia as ga
    import scrape_geo_year as gy
    out, old, n = {}, [], Counter()
    ck = lambda l: _lab_key(l)[0] * 4 + (_lab_key(l)[1] if "Q" in l else _lab_key(l)[1] * 2)
    try:
        asia = json.loads((HERE / "data" / "geo_year_asia.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError) as e:
        print(f"  ⚠ data/geo_year_asia.json 을 못 읽었다({e}) — 일본·홍콩 연간 지역이 통째로 빈다")
        asia = {}
    for k, rec in sorted([("us:" + t, r) for t, r in (_geo_year().get("stocks") or {}).items()] + list(asia.items())):
        t = k[3:]
        fin = FIN_PK.get(k) or {}
        if k not in on_screen or len(fin.get("points") or []) < 2:
            continue
        if k in same and k[:3] != "us:":                      # 지역이 사업부와 같은 값이라 방금 뺀 회사 — 연간으로 되살리지 않는다
            n["사업부와 같음"] += 1
            continue
        g = geo_out.get(k)
        last = max((ck(r[0]) for r in (g or {}).get("pts") or [] if any(v is not None for v in r[1:])), default=0)
        end = ck(fin["points"][-1][0])
        live = last and end - last <= 5
        if live and not g.get("unitNote"):
            n["분기 있음"] += 1
            continue
        if (seg.get(k) or {}).get("ax") == "지역":
            n["사업부가 지역"] += 1
            continue
        rows, revs = _fin_ends(k), {}
        for i in range(3, len(rows)):
            if all(r[2] for r in rows[i - 3:i + 1]) and 250 <= (date.fromisoformat(rows[i][1]) - date.fromisoformat(rows[i - 3][1])).days <= 290:
                revs[rows[i][1][:7]] = sum(r[2] for r in rows[i - 3:i + 1])
        if not revs and rec.get("cur") != (fin.get("cur") or "USD"):
            n["통화 다름"] += 1
            continue
        p = (gy if k[:3] == "us:" else ga).picture(rec, revs)
        if not p:
            n["못 그림"] += 1
            continue
        ends = sorted(rec["y"])
        y = int(ends[-1][2:4]) * 4 + (int(ends[-1][5:7]) + 2) // 3
        if end - y > 6 or int(p["pts"][-1][0][2:]) + 2000 < int(ends[-1][:4]) - 1:        # 2년 넘게 끊긴 연간은 옛 그림이다
            n["오래됨"] += 1
            continue
        if live and len(p["names"]) <= 3:
            continue
        if g and not live:
            old.append(t)
            del geo_out[k]
        out[k] = {"names": p["names"], "pts": p["pts"], "ax": "지역", "fy": int(ends[-1][5:7]), "cur": rec.get("cur") or "USD"}
        if p["marks"]:
            out[k]["marks"] = p["marks"]
            # 나눔이 바뀐 해의 '기타' 는 담긴 나라가 달라 전년비가 뜻이 없다(AMD FY23 기타 국가 +1038%) — 화면이 셈하지 않게 비운다
            out[k]["yoyo"] = {n_: {m_[0]: None for m_ in p["marks"]} for n_ in p["names"] if n_.startswith(("기타", "해외"))}
        # 작년에 거의 없던 지역이 갑자기 커진 해(퀄컴 아일랜드 FY19 +295,600%)는 성장률 그림을 한 점이 다 눌러 버린다 — 새로 생긴 줄로 보고 비운다
        for a, b in zip(p["pts"], p["pts"][1:]):
            tot = sum(x or 0 for x in a[1:])
            for n_, x, z in zip(p["names"], a[1:], b[1:]):
                if x and z and ((x < tot * .01 and z > x * 5) or (x < tot * .05 and z > x * 11)):
                    out[k].setdefault("yoyo", {}).setdefault(n_, {})[b[0]] = None
    print(f"  연간 지역 매출(분기에 안 내는 회사만, 회원님 12/25): {len(out):,}곳({dict(Counter(k[:2] for k in out))}) · 안 그린 까닭 {dict(n)} · 끊긴 옛 분기 그림을 연간으로 바꿈 {len(old)}곳 {old[:20]}")
    return out


def eu_seg_hand(sub="eu_seg", prefix="eu:"):
    """data/eu_seg/<코드>.json → {eu:코드: {seg:{names,pts}, geo:{names,pts}}} — 한국 segments_kr.json 과 같은 모양.
    값은 백만 단위로 적혀 있어 1e6 을 곱한다. 분기(months 3)로 그리고, 분기가 없는 축만 반기(1H·2H)로 — 둘을 섞지 않는다."""
    from scrape_fin_intl import label_of
    fin_lab = {}

    def own(k, end):
        """실적 차트가 이 분기(종료일 ±10일)를 부르는 이름 — 1분기가 16주인 크로거는 종료일 규칙으로는 한 칸 밀리고 해마다 한 분기가 사라졌다(12/24)."""
        if k not in fin_lab:
            f = globals().get("FIN", {}).get(k)
            fin_lab[k] = [(date.fromisoformat(e), l) for e, l in ((pack_fin(f, k).get("_e2l") or {}) if f else {}).items()]
        d = date.fromisoformat(end)
        t = min(fin_lab[k], key=lambda x: abs((x[0] - d).days), default=None)
        return t[1] if t and abs((t[0] - d).days) <= 10 and "Q" in t[1] else None
    out = {}
    srcs = sorted((HERE / "data" / sub).glob("*.json"))
    if sub == "seg_hand":
        # 손값 파일 없이 AI 가 옛 공고로 처음 만든 회사(ai_seg_back.py — 파마론·타이거메드 등, 12/17)
        files = {k for k, r in seg_hand_raw().items() if (r.get("seg") or {}).get("names")}
        srcs += [{"key": k, "cur": v.get("cur"), "unit": "million", "seg": {"names": list(v["names"]), "periods": []}}
                 for k, v in _SEG_HAND_AI.items() if k not in files and v.get("names") and v.get("periods")]
    for p in srcs:
        if isinstance(p, dict):
            rec = p
        else:
          try:
            rec = json.loads(p.read_text(encoding="utf-8"))
          except Exception as e:
            print(f"  유럽 사업부 파일 못 읽음 {p.name}: {e}")
            continue
        rec = hand_next_join(rec) if sub == "seg_hand" else rec   # 새 공시에서 저절로 이은 기간(AI 보다 먼저 — 숫자 열쇠가 더 단단하다)
        # 손값 뒤 새 반기를 AI 가 공고에서 우리 이름으로 읽은 것(data/seg_hand_ai.json — ai_seg_hand.py, 회원님 12/17
        # "수집기 이름이 달라도 AI 가 알아서 채워 넣어야지"). 손값과 같은 기간이면 손값이 이긴다.
        if sub == "seg_hand" and (rec.get("seg") or {}).get("names"):
            more = (_SEG_HAND_AI.get(rec.get("key")) or {}).get("periods") or []
            if more:
                have = {(r.get("end"), r.get("months")) for r in rec["seg"]["periods"]}
                for r in more:
                    if (r.get("end"), r.get("months")) not in have:
                        rec["seg"]["periods"].append(r)
                        for n in r.get("v") or {}:
                            if n not in rec["seg"]["names"]:
                                rec["seg"]["names"].append(n)
                # AI 가 옛 공고로 이은 회사는 사업부 기준이 바뀐 자리에 점선(3%+ 줄 이름이 바뀐 첫 기간 · 한 그림으로 — 안 그러면 화면이 새 기준만 남기고 옛 기간을
                # 잘라 버린다, 12/17 우시앱텍 2022~24 · 파마론 1H26). 큰 줄(5%+) 이름이 바뀐 첫 기간에 단다.
                # 손값에 점선을 사건 이름으로 다 적어 둔 회사(marks_fixed — 우시앱텍 12/17)는 저절로 긋는 '사업부 기준 바뀜'을 더하지 않는다
                if any(r.get("back") for r in more) and not rec["seg"].get("marks_fixed"):
                    from scrape_fin_intl import label_of as _lo
                    ps = sorted(rec["seg"]["periods"], key=lambda r: r["end"])
                    cad_ = ps[-1].get("months")
                    ps = [r for r in ps if r.get("months") == cad_]
                    mk = list(rec["seg"].get("marks") or [])
                    shr = {}
                    for r in ps:
                        v = r.get("v") or {}
                        t = sum(x for x in v.values() if x) or 1
                        for n_, x in v.items():
                            shr[n_] = max(shr.get(n_, 0), (x or 0) / t)
                    labs = [(_lo(r["end"]) if cad_ == 3 else h_label(r["end"])) for r in ps]
                    for n_, sh in shr.items():                 # 3%+ 줄이 처음 생기거나 사라진 자리만(들쭉날쭉한 자잘한 줄은 무시)
                        if sh < 0.03:
                            continue
                        idx = [i for i, r in enumerate(ps) if (r.get("v") or {}).get(n_)]
                        if not idx:
                            continue
                        for i in (idx[0], idx[-1] + 1):
                            if 0 < i < len(ps) and not any(abs(i - labs.index(m_[0])) <= 1 for m_ in mk if m_[0] in labs):
                                mk.append([labs[i], "사업부 기준 바뀜"])
                    mk.sort(key=lambda m_: labs.index(m_[0]) if m_[0] in labs else 0)
                    if mk:
                        rec["seg"]["marks"] = mk
        one = {}
        for ax in ("seg", "geo"):
            g = rec.get(ax) or {}
            names = g.get("names") or []
            byk = {3: {}, 6: {}}
            for r in g.get("periods") or []:
                if r.get("months") not in byk or not r.get("end"):
                    continue
                v = r.get("v") or {}
                # "label" 을 주면 그 이름을 쓴다 — 크로거처럼 1분기가 16주라 종료일로 잡은 이름이 사이트 총매출 줄과 어긋나는 회사.
                lab = r.get("label") or (own(rec.get("key"), r["end"]) or label_of(r["end"]) if r["months"] == 3 else h_label(r["end"]))
                byk[r["months"]][lab] = [(None if v.get(n) is None or v[n] < 0 else round(v[n] * 1e6)) for n in names]
            if _sparse_quarters(byk[3], byk[6]):             # 분기 칸이 몇 개뿐인데 반기는 더 있는 축(중신건투 분기 2칸·반기 17칸) — 반기 그림으로
                for lab, vals in byk[3].items():
                    a_ = byk[3].get(f"{int(lab[0]) - 1}Q{lab[2:]}") if lab[0] in "24" else None
                    if a_:
                        byk[6].setdefault(f"{int(lab[0]) // 2}H{lab[2:]}", [(None if x is None or y is None else x + y) for x, y in zip(a_, vals)])
                byk[3] = {}
            rows = byk[3] if len(byk[3]) >= 2 else byk[6]   # 분기 숫자가 없는 축(인디텍스 브랜드 · ASML 지역)은 반기로
            # 분기 그림인데 그보다 옛 해는 반기만 있으면(우시앱텍 2018~21) — 반기 긴 그림을 따로 붙인다(분기 두 개 합 = 반기).
            hlong = None
            if ax == "seg" and rows is byk[3] and byk[6]:
                hh = dict(byk[6])
                qs = {} if g.get("h_keep") else {lab: vals for lab, vals in byk[3].items()}    # h_keep: 반기 그림의 나눔이 분기 그림과 달라 분기 합을 섞지 않는다
                for lab in list(qs):
                    q, yy = int(lab[0]), lab[2:]
                    if q in (2, 4):
                        a_, b_ = qs.get(f"{q - 1}Q{yy}"), qs[lab]
                        hl = f"{q // 2}H{yy}"
                        if a_ and hl not in hh:
                            hh[hl] = [(None if x is None or y is None else x + y) for x, y in zip(a_, b_)]
                first_q = min((_lab_key(l) for l in byk[3]), default=None)
                if first_q and (g.get("h_keep") or sum(1 for l in byk[6] if _lab_key(l) < first_q) >= 2):
                    hlong = hh
            keep = [j for j in range(len(names)) if any(x[j] is not None for x in rows.values())]
            if len(keep) < 2:
                continue
            pts = [[lab] + [rows[lab][j] for j in keep]
                   for lab in sorted(rows, key=lambda l: (int(l[2:]), int(l[0])))]
            pts = [x for x in pts if any(y is not None for y in x[1:])]
            if len(pts) >= 2:
                one[ax] = {"names": [names[j] for j in keep], "pts": pts}
                if g.get("one_basis"):   # 전 분기가 한 표·한 기준(애니컬러 12/14) — 화면이 '기준 바뀜'으로 자르지 않게
                    one[ax]["one"] = 1
                if g.get("marks"):       # 공시 기준 바뀐 자리 점선(진스크립트 1H24 레전드 연결 제외, 12/17) — 둘로 안 나누고 한 그림에
                    one[ax]["marks"] = g["marks"]
                if g.get("ci"):          # 이름마다 색 번호 — 때가 안 겹치는 옛·새 사업부가 같은 색을 나눠 쓴다(론자 12/22)
                    one[ax]["ci"] = [g["ci"][j] for j in keep]
                if g.get("yoyo"):        # 회사가 같은 기준으로 다시 낸 전년비 {이름: {분기: 비율|null}} — 기준이 바뀐 해(우시앱텍 테스트 2025, 12/17)
                    one[ax]["yoyo"] = g["yoyo"]
                if hlong:
                    kp = [j for j in range(len(names)) if any(x[j] is not None for x in hlong.values())]
                    hp = [[lab] + [hlong[lab][j] for j in kp] for lab in sorted(hlong, key=lambda l: (int(l[2:]), int(l[0])))]
                    hp = [x for x in hp if any(y is not None for y in x[1:])]
                    hn = [names[j] for j in kp]
                    mk = _half_marks(hn, hp)
                    if g.get("hmarks"):  # 반기 그림 점선을 사건 이름으로 손으로(우시앱텍 12/17)
                        mk = [m_ for m_ in g["hmarks"] if m_[0] in [r[0] for r in hp]]
                    if len(hp) >= 4:
                        one[ax]["h"] = {"names": hn, "pts": hp, "marks": mk or [[hp[0][0], ""]]}
                        if g.get("yoyo"):
                            one[ax]["h"]["yoyo"] = g["yoyo"]
        if one:
            out.setdefault(rec.get("key") or prefix + rec.get("code", p.stem), {}).update(one)
    if out:
        print(f"  {sub} 사업부·지역(손으로 모은 것): {len(out):,}곳")
    return out


def _half_marks(hn, hp):
    """반기 긴 그림의 점선 — 3%+ 줄이 처음 생기거나 사라진 반기."""
    mk = []
    for jj, nm in enumerate(hn):
        idx = [i for i, r in enumerate(hp) if r[jj + 1]]
        sh = max(((r[jj + 1] or 0) / (sum(x for x in r[1:] if x and x > 0) or 1)) for r in hp)
        if not idx or sh < 0.03:
            continue
        for i in (idx[0], idx[-1] + 1):
            hl_ = [r[0] for r in hp]
            if 0 < i < len(hp) and not any(abs(i - hl_.index(m_[0])) <= 1 for m_ in mk if m_[0] in hl_):
                mk.append([hp[i][0], "사업부 기준 바뀜"])   # 바로 옆 칸 점선은 하나만(글자 겹침)
    return mk


HALF_KEPT = []       # 손값 분기 그림 아래에 남긴 수집기 반기 그림


def _half_side(was, new, key):
    """손값 **분기** 그림이 수집기의 **반기** 그림을 밀어낼 때, 반기 쪽 나눔이 더 자세하면 버리지 않고 '반기' 그림으로 아래에 남긴다
    (차이나텔레콤: 분기 보고서엔 통신 서비스 합계뿐, 반기 보고서에만 이동통신·유선·산업디지털화 · 보다폰: 나라별은 반기에만)."""
    hp = [r for r in _live(was) if r[0][1:2] == "H"]
    now = {r[0]: r for r in _live(new)}
    if len(hp) < 4 or not now or any(l[1:2] == "H" for l in now):
        return None
    wide = lambda r: sum(1 for x in r[1:] if x)
    more = 0
    for r in hp:
        q = [now.get(f"{2 * int(r[0][0]) - i}Q{r[0][2:]}") for i in (1, 0)]
        more += wide(r) > min(wide(x) if x else 0 for x in q)
    if more < 4:
        return None
    js = [j for j in range(len(was["names"])) if any(r[j + 1] for r in hp)]
    hn, hp = [was["names"][j] for j in js], [[r[0]] + [r[j + 1] for j in js] for r in hp]
    HALF_KEPT.append(key)
    return {"names": hn, "pts": hp, "marks": _half_marks(hn, hp) or [[hp[0][0], ""]]}


def _seg_tail(h, old):
    """손 값(AI 판독) 줄 뒤에 이을 수집기 줄의 이름을 손 값 이름으로 — {수집기 이름: 손 값 이름}. 이름이 같거나, 겹치는 두 칸 넘게 값이 모두 1% 안으로 같으면
    같은 부문이다(자금광업 2899 '제련제품'·'광산물' ↔ '제련 제품'·'광산 제품'). 이름이 맞는 줄만 옮겼더니 1H26 막대에 총매출의 17% 만 섰다(12/24)."""
    A, B = ({r[0]: r[1:] for r in g.get("pts") or []} for g in (h, old))
    out = {n: n for n in old.get("names") or [] if n in h["names"]}
    flat = fixcells.flat                          # 띄어쓰기·가운뎃점만 다른 이름(NEC 'IT 서비스' ↔ 'IT서비스')
    for n in old.get("names") or []:
        w = next((w for w in h["names"] if n not in out and w not in out.values() and w not in (old.get("names") or []) and flat(w) == flat(n) != ""), None)
        if w:
            out[n] = w
    for j, n in enumerate(old.get("names") or []):
        for i, w in enumerate(h["names"] if n not in out else []):
            v = [(A[lab][i], B[lab][j]) for lab in A if lab in B and (A[lab][i] or B[lab][j])]
            if w not in out.values() and len(v) >= 2 and _geo_name(w) == _geo_name(n) and all(x and y and abs(x / y - 1) <= 0.01 for x, y in v):
                out[n] = w
                break
    return out


def _tail_join(h, old, last, rev, word, skip=(), strict=False):
    """손값 그림 h 의 마지막 기간 뒤에 수집기 그림 old 의 새 기간을 잇는다(h 를 고친다) -> 못 이은 기간들.
    예전에는 이름이 같은 줄만 옮겨서, 회사가 그 뒤에 나눔을 바꾸면 **막대가 반 토막** 났다 — HCA 67%(애틀랜틱 그룹 빠짐) · GE헬스케어 30%(AIS) ·
    NEC 24%, 콴타·엔테그리스·JBT 는 한 줄만 남아 그림이 통째로 지워졌다(12/24, 30곳). 이제는 —
      ① 짝 없는 줄을 더해야 합이 회사 매출과 맞으면 새 줄로 더하고 그 자리에 '기준 바뀜' 점선을 단다
      ② 그래도 수집기 합의 90% 가 안 되면 그 기간은 잇지 않는다 — 반쪽 막대는 거짓말이다
    사업부 그림에 지역 이름 줄은 더하지 않는다(수집기가 지역 축을 사업부 자리에 넣은 회사). strict(홍콩) — 절반 넘게 짝이 맞는 기간만 새 줄을 받는다
    (광대홀딩스 1H26: 부문이 아니라 수익 종류로 나눈 줄 셋이 들어왔다)."""
    pair, cut, new = _seg_tail(h, old), [], []
    shr = sorted(sum(x or 0 for x in r[1:]) / rev[r[0]] for r in h["pts"][-8:] if rev.get(r[0]))
    mid = shr[len(shr) // 2] if len(shr) >= 3 and .5 < shr[len(shr) // 2] < 1.5 else 1.0
    rows = [r for r in old.get("pts") or [] if _lab_key(r[0]) > last and r[0] not in skip]
    isgeo = lambda n: n not in ("기타", "법인") and _geo_name(n)                               # noqa: E731
    area = 2 * sum(isgeo(n) for n in h["names"]) >= len(h["names"])
    for r in rows:
        lone = [(n, x) for n, x in zip(old["names"], r[1:]) if x and n not in pair]
        if not lone or not rev.get(r[0]) or sum(1 for x in r[1:] if x) < 2 or word == "사업부" and not area and any(isgeo(n) for n, _x in lone):
            continue
        full, got = (sum(x or 0 for n, x in zip(old["names"], r[1:]) if every or n in pair) / rev[r[0]] / mid for every in (True, False))
        if abs(full - 1) <= .05 and abs(full - 1) + .005 < abs(got - 1) and (got >= .5 or not strict):
            for n, _x in lone:
                w = n if n not in h["names"] else f"{n} (새 기준)"
                pair[n] = w
                new.append(w)
                h["names"].append(w)
                for q in h["pts"]:
                    q.append(None)
    big = lambda q: {n for j, n in enumerate(h["names"]) if (q[j + 1] or 0) > .05 * sum(x or 0 for x in q[1:])}      # noqa: E731
    for r in rows:
        row = [r[0]] + [None] * len(h["names"])
        kin, add = (sum(x or 0 for n, x in zip(old["names"], r[1:]) if n in pair and (pair[n] in new) == late) for late in (False, True))
        worse = add and rev.get(r[0]) and abs((kin + add) / rev[r[0]] / mid - 1) > abs(kin / rev[r[0]] / mid - 1) + .005      # 에코스타 2025년 「기타」 — 부문 간 거래를 빼기 전이라 더하면 넘친다
        for n, x in zip(old["names"], r[1:]):
            if n in pair and not (worse and pair[n] in new):
                row[h["names"].index(pair[n]) + 1] = x
        if sum(x or 0 for x in row[1:]) < .9 * (rev[r[0]] * mid if worse else sum(x or 0 for x in r[1:])):
            cut.append(r[0])
            continue
        if any(x is not None for x in row[1:]):
            labs, ago = [q[0] for q in h["pts"]] + [r[0]], h["pts"][-1]
            if (big(row) - big(ago)) & set(new) and any(row[h["names"].index(n) + 1] is None for n in big(ago)) \
                    and all(abs(labs.index(m[0]) - len(labs) + 1) > 1 for m in h.get("marks") or [] if m[0] in labs):        # 큰 줄이 없어지며 새 줄이 섰다
                h["marks"] = (h.get("marks") or []) + [[r[0], f"{word} 기준 바뀜"]]
            h["pts"].append(row)
    return cut


def _lab_key(lab):
    """'3Q26' · '1H26' → 정렬 열쇠(연도, 분기 순서). 반기는 1H=2분기 끝, 2H=4분기 끝으로."""
    y, q = int(lab[2:]), int(lab[0])
    return (y, q * 2 if lab[1] == "H" else q)


# ── 사업부 그림 손질(12/12 회원님 "남은 회사들도 쫙 다 메워봐") ──
# ① 다른 두 분기 값이 통째로 같으면 하나는 복사된 것(펠로톤 4Q24=4Q25). 매출과 덜 맞는 쪽을 비운다.
# ② 일본: 같은 사업부가 분기마다 다른 한글로 옮겨져 줄이 쪼개진 것(조명기기↔조명)을 잇는다.
#    이름이 닮고(포함 관계·글자쌍 60%+) 값이 앞뒤 분기 ±50% 안일 때만. 값만 보고 잇기는 시험에서 틀린 게 많아 뺐다(화장품→피혁).
import math
def _seg_unswap(g):
    """한 분기에서 두 줄의 값이 통째로 맞바뀐 칸을 되돌린다. [(분기, 이름, 이름)] 을 돌려준다.
    **회사가 XBRL 이름표를 뒤바꿔 단다**(12/24): 테슬라 1Q23 10-Q 는 자동차 매출에 에너지 이름표를, AMD 2023년 10-Q 셋은 데이터센터에
    클라이언트 이름표를 달았다. 본문 표는 멀쩡하다. 다음 해 비교치까지 틀리고 합은 매출과 맞아 검산에 안 걸린다.
    틀린 값이 빈 값보다 나쁘므로 아주 좁게 건다 — 다른 분기의 3/4 이상(여섯 칸 이상)에서 한쪽이 늘 4배 넘게 큰데 이 칸만 거꾸로 4배 넘고,
    맞바꾸면 바로 앞이나 뒤 칸과 둘 다 35% 안으로 이어질 때만. 그보다 애매한 것은 공시를 보고 seg_hand_cells.json 에 적는다."""
    done, pts, names = [], g["pts"], g["names"]
    near = lambda x, y: x and y and x > 0 and y > 0 and 1 / 1.35 <= x / y <= 1.35
    for a in range(1, len(names) + 1):
        for b in range(1, len(names) + 1):
            if a == b:
                continue
            both = [r for r in pts if r[a] and r[b] and r[a] > 0 and r[b] > 0]
            big = [r for r in both if r[a] >= 4 * r[b]]
            if len(big) < 6 or len(big) < 0.75 * (len(both) - 1):
                continue
            for i, r in enumerate(pts):
                if not (r[a] and r[b] and r[a] > 0 and r[b] >= 4 * r[a]):
                    continue
                if any(near(r[b], n[a]) and near(r[a], n[b]) and n[a] >= 4 * n[b]
                       for n in pts[max(0, i - 1):i] + pts[i + 1:i + 2] if n[a] and n[b]):
                    r[a], r[b] = r[b], r[a]
                    done.append((r[0], names[a - 1], names[b - 1]))
    return done


def _seg_fix_dup_rows(g, rev):
    """서로 다른 두 분기의 값이 (값 둘 이상) 완전히 같으면 하나는 복사된 것. 매출과 덜 맞는 쪽을 비운다."""
    pts=g["pts"]; n=0
    sig={}
    for r in pts:
        v=tuple(r[1:])
        if sum(x is not None and x!=0 for x in v)>=2:
            sig.setdefault(v,[]).append(r)
    for v,rs in sig.items():
        if len(rs)<2: continue
        def err(r):
            f=rev.get(r[0]); s=sum(x for x in r[1:] if x)
            return abs(s/f-1) if f else 9
        rs=sorted(rs,key=err)
        for r in rs[1:]:
            for i in range(1,len(r)): r[i]=None
            n+=1
    g["pts"]=[r for r in pts if any(x is not None for x in r[1:])]
    return n
def _seg_merge_split_cols(g):
    """같은 사업부가 분기마다 다른 이름으로 옮겨져 줄이 쪼개진 것을 잇는다.
    B(값 적은 줄)와 A 가 한 분기도 함께 값이 없고, B 의 분기가 A 의 처음~끝 사이에 끼어 있으며,
    B 값이 A 의 앞뒤 분기 값과 ±50% 안일 때만."""
    names=g["names"]; pts=g["pts"]; merged=[]
    col=lambda i:[r[i+1] for r in pts]
    changed=True
    while changed:
        changed=False
        cnt=[sum(x is not None for x in col(i)) for i in range(len(names))]
        for b in sorted(range(len(names)),key=lambda i:cnt[i]):
            if cnt[b]==0: continue
            B=col(b); bq=[j for j,x in enumerate(B) if x is not None]
            best=None
            for a in range(len(names)):
                if a==b or cnt[a]<cnt[b]: continue
                A=col(a); aq=[j for j,x in enumerate(A) if x is not None]
                if not aq or set(aq)&set(bq): continue
                if not any(aq[0]<j<aq[-1] for j in bq): continue
                errs=[]
                for j in bq:
                    nb=[A[k] for k in (j-1,j+1) if 0<=k<len(A) and A[k] is not None]
                    if not nb: continue
                    m=sum(nb)/len(nb)
                    if not m or not B[j] or (m>0)!=(B[j]>0): errs.append(9); continue
                    errs.append(abs(math.log(B[j]/m)))
                if not errs: continue
                e=sorted(errs)[len(errs)//2]
                lim=math.log(1.5) if similar(names[a],names[b]) else -1
                if max(errs)<lim and (best is None or e<best[0]): best=(e,a)
            if best:
                a=best[1]
                for r in pts:
                    if r[b+1] is not None: r[a+1]=r[b+1]
                merged.append((names[b],names[a]))
                for r in pts: del r[b+1]
                del names[b]
                changed=True; break
    return merged

import re as _re
def _norm(x):
    return _re.sub(r"[\s·&()（）㈜\-/]|사업부문|사업부|사업|부문|및|등", "", x)
def similar(x,y):
    x,y=_norm(x),_norm(y)
    if not x or not y or x == "기타" or y == "기타": return False
    if x in y or y in x: return True
    bx={x[i:i+2] for i in range(len(x)-1)} or {x}; by={y[i:i+2] for i in range(len(y)-1)} or {y}
    return dice(x,y)>=0.6

def dice(x,y):
    bx={x[i:i+2] for i in range(len(x)-1)} or {x}; by={y[i:i+2] for i in range(len(y)-1)} or {y}
    return 2*len(bx&by)/(len(bx)+len(by))


def _read_stocks(name):
    p = HERE / "data" / name
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  ! {name} 읽기 실패: {e}")
        return {}


def load_geo():
    """지역별 매출. 미국은 SEC 벌크·제출 서류의 지역 축(geo), 일본은 결산단신의 지역 표."""
    out = {}
    hist = sorted(p.name for p in (HERE / "data").glob("segments_hist_us_s*.json"))
    for name in ("segments_sec_keep.json", "segments_sec.json", "segments_fpi.json") + tuple(hist):
        only_fill = name in hist                        # 옛 이력은 빈 분기만 잇는다(뼈대가 되면 최근 분기가 밀려난다)
        n = 0
        for k, v in (_read_stocks(name).get("stocks") or {}).items():
            g = v.get("geo")
            if g and g.get("names") and g.get("pts"):
                key = k if ":" in k else "us:" + k
                g = dict(g, axis="지역")
                old = out.get(key)
                if old and (only_fill or len(old.get("pts") or []) > len(g["pts"])):
                    splice(old, g)                 # 긴 쪽이 뼈대 — 짧은 쪽은 빈 분기만
                else:
                    if old:
                        splice(g, old)
                    out[key] = g
                n += 1
        if n:
            print(f"  {name}: 지역 {n:,}종목")
    added = 0
    for k, v in (_read_stocks("segments_edgar.json").get("stocks") or {}).items():
        g = v.get("geo")
        if not (g and g.get("names")):
            continue
        key = k if ":" in k else "us:" + k
        g = dict(g, axis="지역")
        if key not in out:
            out[key] = g
        else:
            added += bool(splice(out[key], g))
    for k, v in AXIS_CLASH.items():                 # 사업부 자리에 실렸던 지역 기록(힘스 미국·비미국) — 지역 그림이 없을 때만
        if k not in out and v.get("names") and v.get("pts"):
            out[k] = dict(v, axis="지역")
        elif k in out:
            splice(out[k], dict(v, axis="지역"))
    jp = load_geo_jp()
    for k, v in jp.items():
        out.setdefault(k, v)
    # 회사 IR 원문에서 손으로 옮긴 지역별 매출(data/geo_hand.json) — 수집기가 엉뚱한 표를 집거나 띄엄띄엄 잡은 회사는 이것으로 갈아끼운다.
    # 리크루트 6098(회원님 12/4 "지역별 매출이 엉망"): 결산단신에는 지역 표가 없고 수집기가 두 분기만 집어 막대가 둘뿐이었다 → IR 재무데이터 엑셀.
    for k, v in (_read_stocks("geo_hand.json").get("stocks") or {}).items():
        if v.get("names") and v.get("pts"):
            out[k] = {"names": v["names"], "pts": [list(p) for p in v["pts"]], "axis": v.get("axis") or "지역"}
    print(f"  지역: 미국 서류로 최근 분기를 이은 종목 {added:,} · 일본 {len(jp):,}")
    for k in list(out):
        got = current_basis(out[k])
        if got is None:
            del out[k]
        else:
            out[k] = got
    return out


def load_ord():
    """수주 지표 — {열쇠: {"names": [...], "pts": [[종료일, 값…]]}}.

    미국은 수주잔고(RPO, 회계기준 표준 항목)를 SEC 벌크와 제출 서류에서, 일본은 결산단신의
    수주 표(수주고·수주잔고)에서 받는다. 시점값이라 총매출과 대 보지 않는다.
    """
    out = {}
    rp = {}
    for name in ("segments_sec.json", "segments_edgar.json"):
        for t, rows in (_read_stocks(name).get("rpo") or {}).items():
            have = rp.setdefault("us:" + t, {})
            for d, v in rows:
                have[d] = v
    # SEC companyconcept(scrape_rpo_us.py) — 분기 묶음에는 RPO 가 거의 없어서(4종목) 이쪽이 뼈대다
    for t, rec in (_read_stocks("rpo_us.json").get("stocks") or {}).items():
        have = rp.setdefault("us:" + t, {})
        for d, v in rec.get("pts") or []:
            have.setdefault(d, v)
    # 10-Q 전에 보도자료 본문에서 옮긴 RPO(data/seg_hand_cells.json 의 "rpo" — 오라클 4Q26, 12/15). 공시 값이 오면 그쪽이 이긴다.
    for k, rec in (_read_stocks("seg_hand_cells.json").get("stocks") or {}).items():
        if k.startswith("us:") and rec.get("rpo"):
            have = rp.setdefault(k, {})
            for d, v in rec["rpo"].items():
                have.setdefault(d, v)
    for k, by_d in rp.items():
        if len(by_d) >= 2:
            out[k] = {"names": ["수주잔고(RPO)"], "pts": [[d, v] for d, v in sorted(by_d.items())]}
    jp = load_ord_jp()
    out.update(jp)
    print(f"  수주: 미국 RPO {len(rp):,}종목 · 일본 {len(jp):,}")
    try:
        hand_ord(out)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 공시에서 읽은 수주 붙이기 실패: {e!r}")
    return out


ORD_ALIAS = {"신규 수주": "수주고", "신규수주": "수주고", "신규 수주액": "수주고", "수주액": "수주고", "수주": "수주고", "순수주": "수주고",
             "수주 잔고": "수주잔고", "수주잔액": "수주잔고", "백로그": "수주잔고", "RPO": "수주잔고(RPO)", "잔여 이행의무": "수주잔고(RPO)",
             "남은 이행의무": "수주잔고(RPO)", "수주잔고 (RPO)": "수주잔고(RPO)"}
ORD_COUNT = re.compile(r"\s*\((대|척|건|기|채|가구|세대|명|개|MW|GW|MWh|GWh|톤|만 톤|대수|건수)\)\s*$")   # 돈이 아닌 줄 — 금액 그림에 못 싣는다
ORD_CUR = re.compile(r"\s*\((USD|달러|미국 달러|EUR|유로|CNY|위안|JPY|엔|HKD|홍콩달러)\)\s*$")     # 실적 통화와 다른 돈으로 낸 수주(엠브라에르 잔고는 달러, 실적은 헤알)
ORD_CUR_OF = {"달러": "USD", "미국 달러": "USD", "유로": "EUR", "위안": "CNY", "엔": "JPY", "홍콩달러": "HKD"}
ORD_READ = set()             # 손값 수주가 든 회사
ORD_HAND = {}                # 열쇠 -> 손값에서 온 줄 이름들(kpi_hand 의 같은 그림과 겹치면 하나만 — ord_kpi_tidy)
ORD_KPI = {}                 # 열쇠 -> [운영 지표 그림] — 대수·척수처럼 돈이 아닌 수주


def hand_ord(out):
    """**회사가 직접 발표하는 수주·수주잔고**(보도자료의 backlog·orders·bookings)와 주석의 남은 계약(RPO)을 읽어 옮긴 것(12/24 — 회원님
    "미국은 수주, 수주잔고로 나중에 줄세우기도 하고싶으니까"). 손값 파일(data/seg_hand/<시장_코드>.json)의
    "ord": {"names", "kind": {이름: stock|flow}, "periods": [{end, months, v, src}]} — 백만 단위.
    "only": true 는 수집기 줄을 버리고 손값만, "fix": true 는 겹치는 칸만 손값으로 고친다.
    이름 끝의 (척)·(대)·(달러)는 매출과 단위가 다르다는 표시 — 수주 그림에 섞지 않고 운영 지표 그림으로 보낸다.
    이미 있는 줄(SEC RPO·일본 결산단신)과 같은 이름이면 **빈 칸만** 채우고 새 이름은 줄로 더한다. 흐름값(신규 수주)은 회사 주기와
    같은 길이만 쓴다(분기 회사에 반기·연간 수주를 얹으면 두 배로 솟는다). 잔고는 그날 값이라 길이를 안 따진다."""
    iso = date.fromisoformat
    n = co = 0
    drop = []
    for k, rec in seg_hand_raw().items():
        o = hand_next_join(rec).get("ord") or {}           # 새 공시에서 저절로 이은 수주까지
        if rec.get("ord_drop"):                            # 금액이 아닌 것(결혼식 건수)을 수주로 읽은 회사 — 수집기 줄을 뺀다(쓰카다 2418, 12/24)
            out.pop(k, None)
        if not o.get("names") or not o.get("periods"):
            continue
        fp = [p for p in (FIN.get(k) or {}).get("points") or [] if p.get("end")]
        step = 6 if half_yearly(fp) else 3
        cols, cnt = {}, {}
        for r in o["periods"]:
            if not re.match(r"\d{4}-\d\d-\d\d$", str(r.get("end"))):
                continue
            for nm, x in (r.get("v") or {}).items():
                if x is None or x <= 0 or nm not in o["names"]:
                    continue
                kind = (o.get("kind") or {}).get(nm) or ("stock" if re.search("잔고|RPO|잔액|이행", nm) else "flow")
                if kind == "flow" and r.get("months") != step:
                    continue
                m, c = ORD_COUNT.search(nm), ORD_CUR.search(nm)
                if m:
                    cnt.setdefault((nm, m.group(1)), {})[r["end"]] = x
                    continue
                if c:
                    cu = ORD_CUR_OF.get(c.group(1), c.group(1))
                    if cu != ((FIN.get(k) or {}).get("cur") or rec.get("cur")):   # 다른 통화는 한 그림에 못 섞는다 — 운영 지표로
                        cnt.setdefault((nm, "mil " + cu), {})[r["end"]] = x
                        continue
                    nm = ORD_CUR.sub("", nm)
                cols.setdefault(ORD_ALIAS.get(nm, nm), {})[r["end"]] = round(x * 1e6)
        if step == 6 and fp:                               # 반기 회사 — 반기 끝이 아닌 날(3·9월 말)의 잔고는 앉힐 칸이 없다
            mons = {p["end"][5:7] for p in fp}
            for nm in cols:
                cols[nm] = {e: x for e, x in cols[nm].items() if _near(fp, e) or e[5:7] in mons}
        for (nm, u), d in cnt.items():
            pts = [[q_label(e) if step == 3 else h_label(e), x] for e, x in sorted(d.items())]
            if len(pts) >= 2:
                nm = ORD_CUR.sub("", ORD_COUNT.sub("", nm))
                ORD_KPI.setdefault(k, []).append({"ttl": nm, "unit": u, "names": [nm], "pts": pts, "one": 1, "src": "회사 발표", "fit": 1})
        cols = {nm: d for nm, d in cols.items() if d}
        if o.get("only"):                                  # 옛 줄이 다른 것을 잘못 읽은 회사 — 손값만 쓴다
            out.pop(k, None)
        base = out.get(k)
        cols = {nm: d for nm, d in cols.items() if len(d) >= 2 or (base and nm in base["names"])}
        if not cols:
            if o.get("periods") and k not in ORD_KPI:
                drop.append(k)
            continue
        co += 1
        ORD_READ.add(k)
        base = out[k] = {"names": list((base or {}).get("names") or []), "pts": [list(r) for r in (base or {}).get("pts") or []]}
        for nm, d in cols.items():
            if nm not in base["names"]:
                base["names"].append(nm)
                for r in base["pts"]:
                    r.append(None)
                ORD_HAND.setdefault(k, set()).add(nm)
            j = base["names"].index(nm) + 1
            for e, x in sorted(d.items()):
                r = min((r for r in base["pts"] if abs((iso(r[0]) - iso(e)).days) <= 20), key=lambda r: abs((iso(r[0]) - iso(e)).days), default=None)
                if r is None:
                    r = [e] + [None] * len(base["names"])
                    base["pts"].append(r)
                if r[j] is None or (o.get("fix") and r[j] != x):   # "fix": 몇 칸만 잘못 읽힌 회사 — 겹치는 칸은 손값으로 고치고 새 분기는 수집기가 잇는다
                    r[j] = x
                    n += 1
        base["pts"].sort(key=lambda r: r[0])
    print(f"  공시에서 읽은 수주(seg_hand 의 ord): {n:,}칸 · {co:,}곳 · 대수·다른 통화라 운영 지표로 {len(ORD_KPI):,}곳"
          + (f" · 주기가 안 맞거나 한 칸뿐이라 못 실은 곳 {len(drop)} {drop[:15]}" if drop else ""))


def ord_kpi_tidy(ord_out, kpi):
    """운영 지표(kpi_hand.json)가 이미 그리는 수주잔고·새 수주를 손값 수주가 또 그리지 않게 — 긴 쪽 하나만 남긴다(메드페이스·아이큐비아 등).
    같은 줄인지는 이름(수주잔고 / 새 수주) 또는 값(겹치는 세 칸 이상이 3% 안)으로 본다. 대수로 낸 수주(ORD_KPI)는 운영 지표로 보낸다."""
    same_nm = {"수주잔고": "수주잔고", "새 수주": "수주고"}
    gone = []
    for k, lines in ORD_HAND.items():
        o = ord_out.get(k)
        for c in list(kpi.get(k) or []):
            if not o or len(c.get("names") or []) != 1 or not re.match(r"(mil|bil) ", c.get("unit") or ""):
                continue
            u = 1e6 if c["unit"][0] == "m" else 1e9
            kv = {r[0]: r[1] * u for r in c["pts"] if r[1] is not None}
            for nm in [x for x in lines if x in o["names"]]:
                j = o["names"].index(nm) + 1
                ov = {r[0]: r[j] for r in o["pts"] if r[j] is not None}
                sh = [l for l in ov if l in kv]
                eq = sum(abs(ov[l] - kv[l]) <= max(.03 * abs(kv[l]), .06 * u) for l in sh)
                if not (same_nm.get(c["names"][0]) == nm or (len(sh) >= 3 and eq >= .8 * len(sh))):
                    continue
                if len(ov) > len(kv):
                    kpi[k] = [x for x in kpi[k] if x is not c]
                    gone.append(f"{k} 운영 지표 {c['names'][0]}")
                else:
                    o["names"] = [x for i, x in enumerate(o["names"]) if i != j - 1]
                    o["pts"] = [[r[0]] + [x for i, x in enumerate(r[1:]) if i != j - 1] for r in o["pts"]]
                    gone.append(f"{k} 수주 {nm}")
                    if not o["names"]:
                        ord_out.pop(k, None)
                        o = None
                break
        if not kpi.get(k, True):
            kpi.pop(k)
    for k, cs in ORD_KPI.items():
        have = {(c.get("ttl"), c.get("unit")) for c in kpi.get(k) or []}
        add = [c for c in cs if (c["ttl"], c["unit"]) not in have]
        if add:
            kpi[k] = list(kpi.get(k) or []) + add
    if gone:
        print(f"  수주 그림 두 벌 가운데 짧은 쪽 뺌 {len(gone)}: {gone[:12]}")
    return kpi


def _jp_spans(by_span):
    """{"시작/종료": 값|{이름: 값}} -> [(시작, 종료, {이름: 값})]."""
    out = []
    for k, row in (by_span or {}).items():
        st, _, en = k.partition("/")
        if st and en:
            out.append((st, en, row if isinstance(row, dict) else {"v": row}))
    return out


OTHER_NM = re.compile(r"other|その他|기타|其他|rest of", re.I)


def _fold_other(prev, cur):
    """연간 표가 분기 표보다 거칠게 묶일 때(엔비디아: 9개월은 6지역, 연간은 4지역 — 유럽·기타 아시아가 '기타'로).
    앞 누계에만 있는 이름들을 이번 누계의 '기타' 한 줄로 접는다. 합은 그대로라 빼기가 맞는다. '기타' 가 하나일 때만."""
    extra = [n for n in prev if n not in cur]
    oth = [n for n in cur if n in prev and OTHER_NM.search(n)]
    if not extra or len(oth) != 1 or any(n not in prev for n in cur):
        return prev
    out = {n: v for n, v in prev.items() if n in cur}
    out[oth[0]] = prev[oth[0]] + sum(prev[n] for n in extra)
    return out


def _decum(spans, strict=False, quarterly=None):
    """누계 -> {종료일: {이름: 값}}. 같은 시작일의 바로 앞 누계를 뺀다(결산단신 부문과 같은 셈).
    첫 누계는 한 분기(~125일) 또는 반기일 때만 그대로 쓴다. 사이가 한 분기·한 반기가 아니면 버린다.
    strict: 분기 공시가 있는 회사에서는 한 분기 사이만 뺀다 — 한 분기를 못 읽은 해의 '두 분기 합'이 분기 칸에 앉지 않게(수주).
    quarterly: 분기를 내는 회사인지 밖에서 알 때(매출을 분기로 내면 수주가 반기·기말에만 있어도 True)."""
    by = {}
    for st, en, row in spans:
        by.setdefault(st, {})[en] = row
    # 분기 공시가 하나라도 있는 회사는 반기 누계를 첫 칸으로 안 쓴다 — 1분기 공시를 못 받은 해의 상반기 합이
    # 분기 칸 하나에 앉으면 막대가 두 배로 솟는다. 반기만 내는 회사만 반기 칸을 쓴다.
    if quarterly is None:
        quarterly = any((date.fromisoformat(en) - date.fromisoformat(st)).days <= 125 for st, en, _ in spans)
    out = {}
    for st, ends in by.items():
        order = sorted(ends)
        for i, en in enumerate(order):
            if i == 0:
                d = (date.fromisoformat(en) - date.fromisoformat(st)).days
                if d <= 125 or (not quarterly and 150 <= d <= 220):
                    out[en] = dict(ends[en])
                continue
            gap = (date.fromisoformat(en) - date.fromisoformat(order[i - 1])).days
            if not (60 <= gap <= 125 or (150 <= gap <= 220 and not (strict and quarterly))):
                continue
            prev = ends[order[i - 1]]
            prev = _fold_other(prev, ends[en])
            cut = {n: v - prev[n] for n, v in ends[en].items() if n in prev and v - prev[n] > 0}
            # 이름이 반 넘게 안 맞으면(지역 구분을 바꾼 해) 그 칸은 버린다 — 반쪽 막대가 매출이 준 것처럼 보인다
            if len(cut) >= max(1, (len(ends[en]) + 1) // 2) and len(cut) == len(ends[en]):
                out[en] = cut
    return out


GEO_SAME = {"国内": "日本", "国内売上収益": "日本", "国内売上高": "日本", "日本国内": "日本",
            "その他の地域": "その他", "その他地域": "その他", "その他の国": "その他"}


def _as_rec(qs, axis):
    """{종료일: {이름: 값}} -> 사업부 기록 꼴 {names, pts, axis}. 이름은 마지막 칸 값이 큰 순.
    해마다 표기가 바뀌는 같은 지역(히타치 「国内売上収益」 -> 「日本」)은 한 줄로 잇는다(GEO_SAME)."""
    if axis == "지역":
        qs = {e: {GEO_SAME.get(n, n): v for n, v in r.items()} for e, r in qs.items()}
    if len(qs) < 2:
        return None
    ends = sorted(qs)
    last = qs[ends[-1]]
    names = sorted({n for r in qs.values() for n in r}, key=lambda n: (-(last.get(n) or 0), n))
    return {"names": names, "pts": [[e] + [qs[e].get(n) for n in names] for e in ends], "axis": axis}


GEO_EN = re.compile(r"Japan|America|Europe|Asia|China|Oceania|Overseas|Domestic|EMEA|Region|Area", re.I)


GEO_PICK = []


def _geo_pick_span(k, geo):
    """**석 달치 표와 '누계 − 앞 누계'가 어긋나면 그 회사의 다른 분기와 닮은 쪽을 쓴다**(12/24 니덱 6594).
    결산단신에는 지역 표가 여럿이다 — 니덱은 석 달치로는 「所在地別」(파는 회사 소재지)만, 누계로는 「地域別」(고객 지역)을 실어
    2·3·4분기 칸만 기준이 다른 값이 앉아 일본·기타 아시아가 뒤바뀐 듯 튀었다. 둘 다 회사가 낸 값이고 합도 매출과 맞아 검산으로는 못 가른다.
    잣대는 회계 1분기 칸(누계의 첫 칸이라 늘 누계 표와 같은 기준)의 지역 비중이다. 견줄 1분기가 없으면 손대지 않는다."""
    by, iso = {}, date.fromisoformat
    for sp, row in geo.items():
        st, _, en = sp.partition("/")
        if st and en and isinstance(row, dict):
            by.setdefault(st, {})[en] = row
    first = {min(e): e[min(e)] for e in by.values() if len(e) > 1}      # 누계 묶음의 첫 칸
    first = {en: r for en, r in first.items()
             if any(en in e and (iso(en) - iso(st)).days <= 125 for st, e in by.items())}
    drop = set()
    for st, ends in by.items():
        order = sorted(ends)
        for a, b in zip(order, order[1:]):
            if not 60 <= (iso(b) - iso(a)).days <= 125 or set(ends[a]) != set(ends[b]):
                continue
            cum = {n: ends[b][n] - ends[a][n] for n in ends[b]}
            if min(cum.values()) <= 0:
                continue
            for st2, e2 in by.items():
                one = e2.get(b)
                if st2 == st or one is None or (iso(b) - iso(st2)).days > 125 or set(one) != set(cum) or min(one.values()) <= 0:
                    continue
                if sum(abs(one[n] - cum[n]) > 0.03 * max(one[n], cum[n]) for n in cum) < 2:
                    continue
                refs = [r for en, r in first.items() if abs((iso(en) - iso(b)).days) <= 200 and set(r) == set(cum) and min(r.values()) > 0]
                if not refs:
                    continue

                def far(row):
                    t = sum(row.values())
                    return sum(abs(math.log(row[n] / t * sum(r.values()) / r[n])) for r in refs for n in row)
                if far(cum) < 0.7 * far(one):
                    drop.add(f"{st2}/{b}")
                    GEO_PICK.append((k, b))
    return {sp: row for sp, row in geo.items() if sp not in drop}


def load_geo_jp():
    """일본 지역별 매출 — data/geo_jp.json(scrape_geo_jp.py) 의 누계를 분기로.

    **사업부가 곧 지역인 회사는 안 싣는다**(마키타·덴소·아식스 — 세그먼트 장에 Japan·Europe… 로 태그).
    같은 그림이 두 번 선다.

    첫 규칙(geo)이 못 읽은 기간은 둘째 규칙(g — 부문×지역 표·海外売上高 표·옛 PDF 격자)으로 메운다. 소재지 기준(gl)은
    고객 기준으로 두 분기도 못 세우는 회사에서만 **따로** 쓴다 — 두 기준을 한 줄로 이으면 없던 계단이 생긴다(스즈키)."""
    raw = (_read_stocks("geo_jp.json").get("raw") or {})
    out, more = {}, Counter()
    unit = re.compile(r"[（(](?:百万円|億円|千円)[）)]$")
    tidy = lambda by: {sp: {unit.sub("", n): x for n, x in row.items()} for sp, row in (by or {}).items()}      # noqa: E731
    # 지역이 아닌 줄(12/24 이스즈 7202): 海外売上高 표의 합계 「Ⅰ 海外売上高」·「Ⅱ 連結売上高」·「Ⅲ …の割合」, 부문 사이 거래, 표로 잘못 읽힌 글월
    junk = re.compile(r"連結売上(?:高|収益)|割合|内部売上|^(?:[ⅠⅡⅢ][.．、 ]?|[(（][1-3][)）])\s*海外売上|。|、.{8}")
    for k, v in raw.items():
        v = {**v, **{a: {sp: r for sp, row in v[a].items() if (r := {n: x for n, x in row.items() if not junk.search(n)})} for a in ("geo", "g", "gl") if v.get(a)}}
        if not (v.get("geo") or v.get("g") or v.get("gl")):
            continue
        sg = SEG.get(k) or {}
        nm = sg.get("names") or []
        if nm and sum(1 for n in nm if GEO_EN.search(n)) >= max(2, len(nm) * 0.6):
            continue
        one = lambda by: _as_rec(_decum(_jp_spans(_geo_pick_span(k, by))), "지역")      # noqa: E731,B023
        rec = one(v["geo"]) if v.get("geo") else None
        if v.get("g"):
            wide = one({**tidy(v["g"]), **tidy(v.get("geo"))})
            if wide and len(wide["pts"]) > len((rec or {}).get("pts") or []):
                more["g"] += 1
                rec = wide
        if not rec and v.get("gl"):
            rec = one(tidy(v["gl"]))
            more["gl"] += bool(rec)
        if rec:
            out[k] = rec
    if more:
        print(f"  일본 지역 둘째 규칙: 칸이 는 회사 {more['g']:,} · 소재지 기준으로 새로 선 회사 {more['gl']:,}")
    if GEO_PICK:
        print(f"  일본 지역: 석 달치 표가 누계와 기준이 달라 누계 뺄셈을 쓴 칸 {len(GEO_PICK):,} · {len({k for k, _ in GEO_PICK}):,}곳")
    return out


# 연결 수주를 한 번도 안 적고 **모회사만의 수주(個別)** 만 내는 종합건설사가 여럿이다(고요건설 1893 · 도아건설 1885 · 데쓰겐 1815).
# 켜 두면 이름에 「(개별)」 을 달아 보인다 — 연결 수주와 한 줄로 섞지는 않는다. 끄면 그 회사들의 수주 칸은 빈다.
ORD_SOLO = True
ORD_NAME = {("jp:6141", "수주잔고"): "수주잔고(기계 본체)", ("jp:1946", "수주잔고"): "수주잔고(개별)", ("jp:1718", "수주잔고"): "수주잔고(개별)"}      # DMG모리정기 「機械本体の受注残高」 — 서비스·부품은 안 든다. 손값(seg_hand)과 같은 이름이라 빈 칸이 이어진다


def _ai_ord_jp():
    """AI 가 공시에서 읽어 둔 일본 수주(data/ai_fill*.json 의 oc) -> ({회사: {"oh": {기간: 값}, "ob": {날: 값}}}, {회사: (한 번이라도 읽힌 값들, 분기 매출)}).
    앞의 것은 두 공시가 같은 기간에 같은 값(1% 안)을 준 것만. 한 공시에서만 읽힌 것은 load_ord_jp 가 셈(_ord_sums)으로 확인한 것만 쓴다.
    **단위를 한 번 더 본다** — 백만 엔 표의 숫자를 그대로 엔이라고 적은 것(산키공업 수주잔고 16만 엔)이 14개사 242칸 있었다.
    매출에 견줘 백만 분의 몇이면 백만 배로 되돌리고, 그래도 크기가 안 맞으면 버린다(잔고는 위성 신스펙티브가 한 해 매출의 44배라 100배까지)."""
    got, out, once = {}, {}, {}
    for f in ["ai_fill.json"] + sorted(x.name for x in (HERE / "data").glob("ai_fill_s*.json")):
        for k, v in (_read_stocks(f).get("stocks") or {}).items():
            for kk, lst in (v.get("oc") or {}).items() if k.startswith("jp:") else ():
                if kk[:3] in ("oh|", "ob|"):
                    got.setdefault(k, {}).setdefault(kk, []).extend(x for x in lst if x)
    iso = date.fromisoformat
    for k, d in got.items():
        pts = sorted((p["end"], p["rev"]) for p in (FIN.get(k) or {}).get("points") or [] if p.get("end") and p.get("rev"))
        day = sorted(r / g for (a, _q), (b, r) in zip(pts, pts[1:]) for g in [(iso(b) - iso(a)).days] if 60 <= g <= 200)
        day = day[len(day) // 2] if day else None       # 하루 매출의 가운뎃값

        def size(kk, x):
            if not day:
                return None
            a = kk[3:].split("/")
            return x / (day * (max(1, (iso(a[1]) - iso(a[0])).days) if len(a) == 2 else 365))
        rs = [size(kk, x) for kk, l in d.items() for x in l]
        thou = len(rs) >= 4 and all(r is not None and r < 0.02 and 0.05 <= r * 1e3 <= 30 for r in rs)      # 통째로 천 엔 표(8226)
        cand = {}
        for kk, lst in d.items():
            vals = cand.setdefault(kk, [])
            for x in lst:
                r = size(kk, x)
                if r is None:
                    vals += [x] if x >= 1e8 else []
                elif 0.02 <= r <= (100 if kk[:2] == "ob" else 30):
                    vals.append(x)
                elif r < 1e-4 and 0.02 <= r * 1e6 <= 30:
                    vals.append(x * 1e6)
                elif thou:
                    vals.append(x * 1e3)
            packs = []                                  # 1% 안에서 같은 값끼리 묶는다 — 두 묶음이 같은 횟수로 나오면(도요엔지 6330: 연결 1,447억 · 지분법 회사까지 4,419억) 어느 쪽인지 모른다
            for x in sorted(vals):
                if packs and x - packs[-1][0] <= 0.01 * x:
                    packs[-1].append(x)
                else:
                    packs.append([x])
            packs = sorted((g for g in packs if len(g) >= 2), key=len, reverse=True)
            if packs and (len(packs) == 1 or len(packs[0]) > len(packs[1])):
                out.setdefault(k, {}).setdefault(kk[:2], {})[kk[3:]] = packs[0][len(packs[0]) // 2]
        once[k] = (cand, pts)
    return out, once


def _ord_sums(cand, pts):
    """한 공시에서만 읽힌 수주 가운데 셈으로 확인되는 것 -> {"oh|시작/종료" · "ob|날": 값}. pts = [(분기말, 매출)].
      · 앞 누계 + 다음 석 달 = 다음 누계(무라타 673,869 + 753,417 = 1,427,286)
      · 앞 잔고 + 수주 − 매출 = 잔고(어드밴테스트 422억 + 494억 − 407억 = 509억)
    적힌 자릿수(백만 엔·억 엔)의 반올림만큼만 봐준다. 다시 읽은 회사에서 대 보니 105칸 가운데 104칸이 둘째 규칙의 값과 같았다(12/24)."""
    iso, out = date.fromisoformat, {}
    oh = {tuple(k[3:].split("/")): set(v) for k, v in cand.items() if k[:2] == "oh" and v}
    ob = {k[3:]: set(v) for k, v in cand.items() if k[:2] == "ob" and v}
    nxt = lambda e: (iso(e) + timedelta(days=1)).isoformat()                                      # noqa: E731

    def unit(*vs):
        u = 1e9
        while u > 1e3 and any(abs(x / u - round(x / u)) > 1e-6 for x in vs):
            u /= 10
        return u
    for (s_, e), whole in oh.items():
        for (s1, e1), head in oh.items():
            for c in whole if s1 == s_ and e1 < e else ():
                for a in head:
                    for b in oh.get((nxt(e1), e)) or ():
                        if abs(a + b - c) <= 1.5 * unit(a, b, c):
                            out.update({f"oh|{s_}/{e}": c, f"oh|{s1}/{e1}": a, f"oh|{nxt(e1)}/{e}": b})
        o = (iso(s_) - timedelta(days=1)).isoformat()
        q = [r for x, r in pts if iso(s_) < iso(x) <= iso(e) + timedelta(days=5)]
        if not q or len(q) != round((iso(e) - iso(s_)).days / 91.3):
            continue
        for a in ob.get(o) or ():
            for h in whole:
                for b in ob.get(e) or ():
                    if abs(a + h - sum(q) - b) <= 2.5 * unit(a, h, b) + 0.0002 * b:
                        out.update({f"ob|{o}": a, f"oh|{s_}/{e}": h, f"ob|{e}": b})
    return out


def load_ord_jp():
    """일본 수주 — 受注高(누계 -> 분기) · 受注残高(그날 잔액).

    값이 오는 길은 넷이고 위의 것이 이긴다. 겹치는 기간이 1% 넘게 어긋나면 아래 것을 버리고 로그에 찍는다.
      1. **둘째 규칙**(scrape_geo_jp.py 의 "t" — 매출·합계·기초잔고로 증거를 댄 표와 글): geo_jp.json 의 raw[…]["t"] 와,
         보관소 2016년치부터 한 번에 다시 읽어 둔 data/ord_jp_hist.json(안 바뀌는 옛 값).
      2. 첫 규칙(raw 의 oh·ob, PDF 두 공시가 맞은 ohp·obp). 토목 소계를 합계로 읽는 따위의 틀린 값이 있어
         **공시를 다시 읽은 회사(ord_jp_hist.json 의 codes · geo_jp.json 의 tcodes)에서는 안 쓴다.** 아직 안 읽은 회사는
         ord_mcp_jp.json 의 "raw_bad" 에 적힌 것만 빼고 쓴다(겹치는 값의 8할이 맞을 때).
      3. data/ord_mcp_jp.json 의 stocks — 결산단신 글을 따로 읽어 둔 2024년~ 값.
      4. AI 가 읽어 둔 값(_ai_ord_jp) — **누계째 합친다**. 예전에는 분기로 되돌린 뒤 화면에 붙여(load_ai_fill), 개별(모회사만) 값이
         「수주고」 라는 다른 줄로 나란히 서고(도다·도아건설) 두 분기 합이 한 분기 칸에 들어갔다."""
    gj, hj = _read_stocks("geo_jp.json"), _read_stocks("ord_jp_hist.json")
    raw, hist = (gj.get("raw") or {}), (hj.get("stocks") or {})
    again = {"jp:" + str(c) for c in list(hj.get("codes") or []) + list(hj.get("part") or []) + list(gj.get("tcodes") or {})}
    ai, once = _ai_ord_jp()
    mcp = _read_stocks("ord_mcp_jp.json")
    bad, drop, fixed, only, mcp = (mcp.get(x) or {} for x in ("raw_bad", "drop", "fix", "raw_solo", "stocks"))
    iso = date.fromisoformat
    out, log = {}, {"겹침 어긋남": [], "첫 규칙 버림": [], "전년 칸과 어긋남": [], "전년 칸과 크게 어긋남": [], "이듬해 다시 적은 값으로": [], "매출과 크기가 다름": [], "잔고가 아님": [], "개별": [], "AI 값을 안 씀": [], "반기 합이라 뺌": [], "같은 해의 다른 칸이 어긋남": [], "두 해 넘게 멈춰 뺌": []}
    n_src = Counter()

    def confirmed(by_key, main):
        """PDF 에서 읽은 '확인 전' 값 {열쇠: [공시마다 값]} 중 **두 공시가 1% 안에서 맞는 것**(또는 HTML 값과 맞는 것)만.
        그해 공시의 당기 칸과 이듬해 공시의 전기 칸이 같은 기간을 말하므로, 둘이 맞으면 칸을 제대로 읽은 것이다."""
        ok = {}
        for key, vals in (by_key or {}).items():
            if key in main:
                continue
            vals = [x for x in vals if x]
            if any(abs(a - b) <= 0.01 * max(a, b) for i, a in enumerate(vals) for b in vals[i + 1:]):
                ok[key] = sorted(vals)[len(vals) // 2]
        return ok

    def near(d, key):
        """같은 기간의 열쇠 — 끝(과 시작)이 이레 안(20일 결산을 월말로 적은 자료)."""
        if key in d:
            return key
        a = key.split("/")
        for x in d:
            b = x.split("/")
            if len(a) == len(b) and all(abs((iso(p) - iso(q)).days) <= 7 for p, q in zip(a, b)):
                return x
        return None

    # 앞서 온 값이 억 엔까지만 적힌 것이고 뒤에 온 값이 그 반올림 안이면 더 잘게 적힌 쪽을 쓴다(도요엔지니어링 6330 「1,758億円」 = 175,809백만 엔)
    finer = lambda p, q: q if p % 1e8 == 0 and q % 1e8 and abs(p - q) < 1e8 else p                # noqa: E731

    def clash(have, add):
        """더하려는 누계 가운데 **같은 해의 다른 칸이 이미 있는 값과 어긋난 해**의 시작일들 — 그 해는 기준이 다른 표라 한 칸도 안 섞는다.
        스미토모중기계(6302)는 결산기를 바꾼 해에 전년을 새 기준으로 다시 적어(1분기 243,161 → 351,118), 9개월 895,168 을 옛 상반기 489,458 에서 빼면
        3분기가 4,057억으로 솟았다."""
        return {x.split("/")[0] for x, y in add.items() if "/" in x for z in [near(have, x)] if z and y and abs(have[z] - y) > 0.01 * max(have[z], y)}

    def two(t, kind, k=""):
        """둘째 규칙의 이번 칸 + 전년 칸. 전년 칸은 이듬해 공시가 다시 적은 같은 기간의 값이라, 반 넘게 어긋나면 어느 쪽인지 모른다 — 통째로 버린다.
        (회계기준·지배력이 바뀐 해에 다시 적은 것은 한두 해뿐이라 그대로 둔다.)

        **한 해 안에서 기준이 갈리면 이듬해 값으로 맞춘다** — 나브테스코는 2025년 3분기 공시부터 판 사업을 뺀 수주만 적어(반기 174,433 → 9개월 235,381)
        빼면 3분기가 반 토막 난다. 이듬해 공시가 앞 칸을 다시 적었고(반기 149,113) 뒤 칸은 백만 엔까지 그대로면 앞 칸도 다시 적은 값이 같은 기준이다.
        억 엔으로 줄여 다시 적은 것(요코가와브리지)은 고친 값이 아니라 반올림이다."""
        cur, last = dict(t.get(kind) or {}), (t.get(kind[:2] + "l" if len(kind) == 2 else kind + "l") or {})
        both = [(cur[x], v) for x, v in last.items() if x in cur]
        if len(both) >= 3 and sum(abs(p - q) > 0.03 * max(p, q) for p, q in both) * 2 > len(both):
            return None
        years = {}
        for x in cur if kind[:2] == "oh" else ():
            years.setdefault(x.split("/")[0], []).append(x)
        for xs in years.values():
            xs.sort(key=lambda x: x.split("/")[1])
            for i, x in enumerate(xs[:-1]):
                v, was = last.get(x), cur[x]
                if v and 0.0005 < abs(v - was) / max(v, was) <= 0.35 and (v % 1e8 or not was % 1e8) and any(last.get(y) and abs(last[y] - cur[y]) <= 0.0005 * cur[y] for y in xs[i + 1:]) \
                        and v < cur[xs[i + 1]] and (not i or v > cur[xs[i - 1]]):
                    cur[x] = v
                    log["이듬해 다시 적은 값으로"].append(f"{k} {kind} {x} {was / 1e6:,.0f}→{v / 1e6:,.0f}")
        # 이듬해 공시의 전년 칸과 셋에 하나 넘게 어긋나면 둘 중 하나는 딴 칸을 읽은 것이다(오모토구미 1793: 전년 줄 69,785 를 이번 값으로, 이듬해 칸은 35,721).
        # 앞뒤 누계 사이에 드는 쪽이 하나뿐이면 그것을, 아니면 그 칸은 비운다
        last = dict(last)
        for x, v in list(last.items()):
            a = cur.get(x)
            if not a or not v or abs(a - v) <= 0.35 * max(a, v):
                continue
            fit = [False, False]
            if "/" in x:
                st, en = x.split("/")
                yr = [(z.split("/")[1], y) for z, y in cur.items() if z != x and z.startswith(st + "/")]
                lo, hi = max([y for e, y in yr if e < en], default=0), min([y for e, y in yr if e > en], default=float("inf"))
                fit = [len(yr) > 0 and lo <= w <= hi for w in (a, v)]
            del last[x]
            if fit == [False, True]:
                cur[x] = v
            elif fit != [True, False]:
                del cur[x]
            log["전년 칸과 크게 어긋남"].append(f"{k} {kind} {x} {a / 1e6:,.0f}≠{v / 1e6:,.0f} → {cur.get(x, 0) / 1e6:,.0f}")
        off = clash(cur, last)
        for x, v in last.items():
            if near(cur, x) is not None:                 # 2월 결산 분기는 전년 칸의 끝날이 2/28·2/29·3/1 로 갈린다(나카키타 6496) — 같은 칸이다
                continue
            if x.split("/")[0] in off:
                log["같은 해의 다른 칸이 어긋남"].append(f"{k} 전년 칸 {x} {v / 1e6:,.0f}")
                continue
            cur[x] = v
        return cur
    def first_ok(old, got, kind, cum, revs):
        """공시를 다시 읽은 회사에서 첫 규칙의 값을 써도 되나 — **둘째 규칙이 못 읽은 칸을 메울 때만**. 마키노(6135)는 둘째 규칙이 상반기 공시와 잔고 줄을
        못 읽어, 다시 읽자마자 맞는 값 여덟 분기와 수주잔고 줄이 통째로 사라졌다(12/24).
          · 둘째 규칙과 겹치는 칸이 셋 넘고 열에 아홉이 0.1% 안에서 같다 — 같은 칸을 읽은 것이다
          · 잔고는 겹치는 칸이 없어도 「앞 잔고 + 수주 − 매출 = 새 잔고」 가 네 번 넘게, 열에 여덟 맞으면 쓴다(매출의 3% 안)"""
        pair = [(got[near(got, x)], y) for x, y in old.items() if near(got, x)]
        if len(pair) >= 3:
            return sum(abs(p - q) <= 0.001 * max(p, q) for p, q in pair) >= 0.9 * len(pair)
        if kind != "ob" or pair or not cum.get("oh"):
            return False
        q = {e: r["v"] for e, r in _decum(_jp_spans(cum["oh"]), strict=True, quarterly=True).items() if r.get("v")}
        ends, hit = sorted(old), []
        for a, e in zip(ends, ends[1:]):
            r, o = (next((d[x] for x in d if abs((iso(x) - iso(e)).days) <= 7), None) for d in (revs, q))
            if r and o and 80 <= (iso(e) - iso(a)).days <= 100:
                hit.append(abs(old[a] + o - r - old[e]) <= 0.03 * r)
        return len(hit) >= 4 and sum(hit) >= 0.8 * len(hit)
    for k in sorted(set(raw) | set(hist) | set(mcp) | set(once)):
        v, h = raw.get(k) or {}, (hist.get(k) or {}).get("t") or {}
        t = {f: {**(h.get(f) or {}), **((v.get("t") or {}).get(f) or {})} for f in ("oh", "ob", "ohl", "obl", "ohs", "obs", "ohsl", "obsl")}
        for sp, r in ((mcp.get(k) or {}).get("cum") or {}).items():      # 모회사만의 값(個別)으로 옮겨 둔 것 — 연결 칸에 섞지 않는다(마쓰이건설 1810 · 신일본건설 1879)
            for f, x in (("ohs", sp), ("obs", sp.split("/")[1])):
                if r.get(f) and near(t[f], x) is None:
                    t[f][x] = r[f]
        no = bad.get(k) or {}
        revs = {p["end"]: p["rev"] for p in (FIN.get(k) or {}).get("points") or [] if p.get("end") and p.get("rev")}
        cum = {}
        for kind in ("oh", "ob"):
            got = two(t, kind, k)
            if got is None:
                log["전년 칸과 어긋남"].append(f"{k} {kind}")
                got = {}
            n_src["둘째 규칙"] += len(got)
            old = {x: y for x, y in (v.get(kind) or {}).items() if y}
            old.update(confirmed(v.get(kind + "p"), old))
            cut = no.get(kind)
            old = {} if cut == "*" else {x: y for x, y in old.items() if x not in (cut or [])}
            if k in again and old:                       # 이듬해 공시가 기준을 바꿔 다시 적은 해는 뺀다(스미토모중기계 6302 — 새 기준 9개월에서 옛 상반기를 빼면 4,057억)
                redo = clash(got, t[kind + "l"])
                old = {x: y for x, y in old.items() if x.split("/")[0] not in redo} if first_ok(old, got, kind, cum, revs) else {}
            if kind in (only.get(k) or []):              # 첫 규칙이 회사 전체라고 읽었지만 원문은 「（単体）」 인 표(도켄코퍼레이션)
                t[kind + "s"], old = {**old, **t[kind + "s"]}, {}
            pair = [(got[near(got, x)], y) for x, y in old.items() if near(got, x)]
            if old and got and k not in again and (len(pair) < 3 or sum(abs(p - q) <= 0.01 * max(p, q) for p, q in pair) < 0.8 * len(pair)):
                log["첫 규칙 버림"].append(f"{k} {kind} 겹침 {len(pair)}")
                old = {}
            for src, d in (("첫 규칙", old), ("따로 읽은 것", {x: r[kind] for x, r in ((mcp.get(k) or {}).get("cum") or {}).items() if r.get(kind)} if kind == "oh"
                                                       else {x.split("/")[1]: r[kind] for x, r in ((mcp.get(k) or {}).get("cum") or {}).items() if r.get(kind)})):
                off = clash(got, d)
                for x, y in d.items():
                    z = near(got, x)
                    if z is None and x.split("/")[0] in off:
                        log["같은 해의 다른 칸이 어긋남"].append(f"{k} {src} {x} {y / 1e6:,.0f}")
                    elif z is None:
                        got[x] = y
                        n_src[src] += 1
                    elif abs(got[z] - y) <= 0.01 * max(got[z], y):
                        got[z] = finer(got[z], y)
                    else:
                        log["겹침 어긋남"].append(f"{k} {kind} {x} {got[z] / 1e6:,.0f}≠{y / 1e6:,.0f}")
            for x in (drop.get(k) or {}).get(kind) or []:
                got.pop(near(got, x), None)
            for x, y in ((fixed.get(k) or {}).get(kind) or {}).items():       # 회사가 뒤에 새 기준으로 다시 적거나 정정 공시로 고친 값 — 수집기는 「訂正」 결산단신을 안 읽는다(쓰바키모토 6371: 569億46百万 → 680億48百万)
                got[near(got, x) or x] = y
            cum[kind] = got
        # AI 가 한 공시에서만 읽은 값 — 이미 있는 값(연결)이나 저희끼리 셈이 맞으면 쓴다
        if k in once:
            cand, pts = once[k]
            pool = {x: list(v_) for x, v_ in cand.items()}
            for kind in ("oh", "ob"):
                for x, y in cum[kind].items():
                    pool.setdefault(f"{kind}|{x}", []).extend([y] if y else [])
            for x, y in _ord_sums(pool, pts).items():
                if cand.get(x) and any(abs(y - z) <= 0.001 * y for z in cand[x]):
                    ai.setdefault(k, {}).setdefault(x[:2], {}).setdefault(x[3:], y)
        # AI 값 — 겹치는 기간의 값이 연결과 같으면 연결에, 개별(모회사만)과 같으면 개별에 넣는다(빈 기간만)
        side = {}
        for kind, a in (ai.get(k) or {}).items():
            hit = [[abs(d[z] - y) / max(d[z], y) for x, y in a.items() for z in [near(d, x)] if z] for d in (cum[kind], {**t[kind + "sl"], **t[kind + "s"]})]
            good = [(sum(g <= 0.0005 for g in h_), n) for n, h_ in zip(("개별", "연결"), hit[::-1]) if h_ and sum(g <= 0.01 for g in h_) >= 0.8 * len(h_)]
            # 개별이 연결과 1% 도 안 다른 회사(뎃켄 1815)가 있어 '1% 안' 만으로는 못 가른다 — 끝자리까지 같은 칸이 많은 쪽
            side[kind] = max(good, key=lambda g: (g[0], g[1] == "연결"))[1] if good else "" if not any(hit) else "다름"
        for kind, a in (ai.get(k) or {}).items():
            sd = side[kind] or next((x for x in side.values() if x), "연결")
            if sd == "다름":
                log["AI 값을 안 씀"].append(f"{k} {kind} {len(a)}칸")
                continue
            d = cum[kind] if sd == "연결" else t[kind + "s"]
            off = clash(d, a)
            for x, y in a.items():
                z = near(d, x)
                if x in ((drop.get(k) or {}).get(kind) or []):
                    continue
                if z is None and x.split("/")[0] in off:
                    log["같은 해의 다른 칸이 어긋남"].append(f"{k} AI {x} {y / 1e6:,.0f}")
                    continue
                if z:
                    d[z] = finer(d[z], y)
                elif sd == "연결" or near(t[kind + "sl"], x) is None:
                    d[x] = y
                    n_src["AI 읽음"] += 1
        # 마지막 검산 — 첫 규칙이 「受注金額」 칸(쇼에이)·매출 칸(노미방재)을 잔고로, 앞 기말 잔고를 수주로(도요카네쓰) 읽은 적이 있다
        same = lambda p, q: abs(p - q) <= 0.001 * max(p, q)                                      # noqa: E731
        flow, yrs = {x.split("/")[1]: (x.split("/")[0], y) for x, y in cum["oh"].items()}, {}
        for e in revs:
            for m in (3, 6, 9, 12):                      # 그 분기말까지 석·여섯·아홉·열두 달 매출
                xs = [r for x, r in revs.items() if 0 <= (iso(e) - iso(x)).days < m * 30.5 - 20]
                if len(xs) == m // 3:
                    yrs[e, m] = sum(xs)
        hits = [e for e, y in cum["ob"].items() if y and ((e in flow and same(y, flow[e][1])) or any((e, m) in yrs and same(y, yrs[e, m]) for m in (3, 6, 9, 12)))]
        if len(hits) >= 2 and len(hits) * 3 >= len(cum["ob"]):
            log["잔고가 아님"].append(f"{k} {len(hits)}/{len(cum['ob'])}칸이 그 기간 매출·수주와 같다")
            cum["ob"] = {}
        for kind in ("oh", "ob"):
            rep = [y for y, n in Counter(round(y / 1e6) for y in cum[kind].values() if y and y >= 3e8).items() if n >= 3]
            if rep:
                log["잔고가 아님"].append(f"{k} {kind} 같은 값이 세 칸 넘게 {rep[0]:,}")
                cum[kind] = {x: y for x, y in cum[kind].items() if round((y or 0) / 1e6) not in rep}
        # 매출을 분기로 내는 회사의 '반기 합'(수주를 2분기·기말에만 적는 회사)은 분기 칸에 못 싣는다 — 한 분기 사이의 뺄셈(12개월 − 9개월)만 남긴다
        qly = True if (FIN.get(k) or {}).get("freq") == "Q" else None
        q = {e: r["v"] for e, r in _decum(_jp_spans(cum["oh"]), strict=True, quarterly=qly).items() if r.get("v")}
        if qly and not q and _decum(_jp_spans(cum["oh"]), strict=True):
            log["반기 합이라 뺌"].append(k)
        rat = sorted(y / r for e, y in q.items() for r in [next((rv for x, rv in revs.items() if abs((iso(x) - iso(e)).days) <= 7), None)] if r)
        if len(rat) >= 3 and (not 0.04 <= rat[len(rat) // 2] <= 20 or sum(abs(x - 1) <= 0.001 for x in rat) >= 0.8 * len(rat)):
            log["매출과 크기가 다름"].append(f"{k} 가운뎃값 {rat[len(rat) // 2]:.3f}배")          # 단위를 잘못 읽었거나 매출 줄을 읽었다
            q = {}
        cols = [("수주고", q), ("수주잔고", {e: x for e, x in cum["ob"].items() if x})]
        if ORD_SOLO:
            for j, kind in ((0, "ohs"), (1, "obs")):
                got = two(t, kind, k) or {}
                d = {e: r["v"] for e, r in _decum(_jp_spans(got), strict=True, quarterly=qly).items() if r.get("v")} if j == 0 else {e: x for e, x in got.items() if x}
                if len(d) >= max(4, 2 * len(cols[j][1])):    # 연결이 몇 칸뿐이고 개별이 두 배 넘게 길면 옆에 따로 세운다(신일본건설 1879: 연결은 연간뿐, 개별은 분기마다)
                    if len(cols[j][1]) >= 2:
                        cols.append((cols[j][0] + "(개별)", d))
                    else:
                        cols[j] = (cols[j][0] + "(개별)", d)
                    log["개별"].append(k)
        # 그림은 1Q18 부터다 — 그 뒤 값이 두 칸이 안 되는 줄은 빈 그림이 된다(오바야시 1802 의 2016년 개별 수주, 오빅의 2018년에 끊긴 잔고)
        cols = [(n, d) for n, d in cols if sum(e >= "2018-02-10" for e in d) >= 2]
        # 멈춘 그림은 뺀다 — 사업부·지역과 같은 잣대(회사 최신 분기보다 여덟 분기 넘게 앞에서 끝난 것). 수주를 그만 적는 회사다(어드밴테스트는 2022년 3월까지).
        # 한 줄만 멈췄으면 여덟 칸이 안 되는 것만 뺀다(니시마쓰건설의 잔고 두 칸) — 레이저텍의 수주고 스물여섯 칸은 잔고 옆에 그대로 둔다
        old = {n for n, d in cols if revs and (iso(max(revs)) - iso(max(d))).days > 775}
        if old:
            gone = [n for n, d in cols if n in old and (len(old) == len(cols) or sum(e >= "2018-02-10" for e in d) < 8)]
            cols = [(n, d) for n, d in cols if n not in gone]
            if gone:
                log["두 해 넘게 멈춰 뺌"].append(f"{k} {'·'.join(gone)}")
        ends = sorted({e for _n, d in cols for e in d})
        if len(ends) >= 2:
            out[k] = {"names": [ORD_NAME.get((k, n), n) for n, _d in cols], "pts": [[e] + [d.get(e) for _n, d in cols] for e in ends]}
    print("  일본 수주 자료(누계 칸): " + " · ".join(f"{a} {b:,}" for a, b in n_src.items()))
    for a, b in log.items():
        if b:
            print(f"    {a} {len(b):,}: {'; '.join(dict.fromkeys(b[:12]))}")
    return out


GEO = load_geo()
ORD = load_ord()


# ── AI 빈칸 메우기(ai_fill.py → data/ai_fill.json) ───────────────────────
# 규칙 수집기가 끝내 못 채운 분기만 AI 가 공시 원문에서 읽어 둔다(검산: 기간 합 = 총매출 2% 안).
# 여기서는 **빈 분기만** 채운다 — 이미 있는 값은 절대 안 덮는다. 이름은 겹치는 분기의 값이 같으면(0.5% 안) 같은 줄로 본다.
def _ai_fill_one(base, add):
    """base 에 add 의 빈 분기를 채운다 -> (새 기록, 채운 칸 수)."""
    if not add or len(add.get("pts") or []) < 1:
        return base, 0
    if not base:
        return (add, len(add["pts"])) if len(add["pts"]) >= 2 else (base, 0)
    bpts = [r for r in base["pts"] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))]
    if len(bpts) != len(base["pts"]):
        return base, 0
    bnames, anames = base["names"], add["names"]
    def near(e, rows):
        d = date.fromisoformat(e)
        return next((r for r in rows if abs((date.fromisoformat(r[0]) - d).days) <= 20), None)
    # 이름 짝: 같은 열쇠 이름, 아니면 겹치는 분기의 값이 0.5% 안에서 늘 같은 줄
    mp = {}
    for j, an in enumerate(anames):
        k = seg_key(an)
        hit = next((i for i, bn in enumerate(bnames) if (k and seg_key(bn) == k) or seg_ko(bn) == seg_ko(an)), None)
        if hit is None:
            cand = {}
            for r in add["pts"]:
                br = near(r[0], bpts)
                if not br or r[j + 1] is None:
                    continue
                for i in range(len(bnames)):
                    bv = br[i + 1]
                    if bv:
                        cand.setdefault(i, []).append(abs(r[j + 1] / bv - 1) <= 0.005)
            ok = [i for i, v in cand.items() if v and all(v)]
            hit = ok[0] if len(ok) == 1 else None
        if hit is not None and hit not in mp.values():
            mp[j] = hit
    overlap = any(near(r[0], bpts) for r in add["pts"])
    rows, n = list(base["pts"]), 0
    names = list(bnames)
    if not mp and not overlap:
        # 옛 기준(이름이 통째로 다른 앞 기간) — 새 이름을 붙여 앞에 잇는다. 그림이 '옛 기준' 칸으로 가른다.
        if max(r[0] for r in add["pts"]) >= min(r[0] for r in bpts):
            return base, 0
        names = bnames + anames
        rows = [[r[0]] + [None] * len(bnames) + list(r[1:]) for r in add["pts"]]
        rows += [list(r) + [None] * len(anames) for r in base["pts"]]
        return dict(base, names=names, pts=sorted(rows, key=lambda r: r[0])), len(add["pts"])
    # **기준이 다른 표를 섞지 않는다**(11/04 SN: SEC 는 North America·Europe, AI 는 Domestic·International 이라
    # 한 그림에 분기마다 번갈아 서서 차트가 깨졌다). 짝이 하나도 없는데 같은 분기가 겹치면 다른 축이다 —
    # 섞지 말고 분기가 더 많은 쪽 하나만 쓴다(AI 쪽도 분기 합이 총매출 3% 안이라는 검산을 이미 통과했다).
    if not mp and overlap:
        return (add, len(add["pts"])) if len(add["pts"]) > len(bpts) and len(add["pts"]) >= 4 and \
            sorted((date.fromisoformat(b[0]) - date.fromisoformat(a[0])).days
                   for a, b in zip(sorted(add["pts"]), sorted(add["pts"])[1:]))[(len(add["pts"]) - 1) // 2] <= 120 \
            else (base, 0)
    # 짝이 일부만 있을 때(SN: 2022 년은 North America·Europe, 2023 년부터는 Domestic·International) — 짝 없는
    # 이름이 대부분인 분기들이 따로 한 기준이다. 그 기준의 분기가 나머지 전부보다 많으면 그쪽 하나만 쓴다.
    def _mapped_share(r):
        tot = sum(abs(v) for v in r[1:] if v)
        return (sum(abs(r[j + 1]) for j in mp if r[j + 1]) / tot) if tot else 1
    um = [r for r in add["pts"] if _mapped_share(r) < 0.5]
    def _dense(rows):                                   # 띄엄띄엄한 분기를 통째로 쓰면 반기로 읽혀 이름이 틀어진다(SN 1Q23 -> 2H22)
        ds = sorted(date.fromisoformat(r[0]) for r in rows)
        gaps = sorted((b - a).days for a, b in zip(ds, ds[1:]))
        return bool(gaps) and gaps[len(gaps) // 2] <= 120
    if um and len(um) > len(bpts) + len(add["pts"]) - len(um) and _dense(um):
        keep = [j for j in range(len(anames)) if j not in mp and any(r[j + 1] for r in um)]
        alt = {"names": [anames[j] for j in keep], "pts": [[r[0]] + [r[j + 1] for j in keep] for r in um]}
        return dict(base, **alt), len(um)
    # 짝이 없는 이름(그해에만 쓴 지역 구분 — 엔비디아 'Other Asia Pacific')은 새 줄로 붙인다. 빈 분기 칸만 채우므로
    # 있는 값과 섞이지 않는다. 그 줄은 최근에 값이 없어 그림이 '옛 기준' 칸으로 가른다.
    extra = {}
    for r in add["pts"]:
        br = near(r[0], bpts)
        if br:
            # **반쪽 칸은 AI 값으로 채운다**(11/04). 벌크에 한두 부문만 있는 분기(CAT 금융 부문 한 줄 등)는 '있는 칸'이라
            # AI 가 원문에서 검산까지 통과한 값(5,244칸)을 읽어 놓고도 1,836칸만 들어갔다. 짝이 맞는 이름의 빈칸만 채우고
            # 있는 값은 안 바꾼다 — 채운 뒤 합이 원래의 1.4배를 넘을 때만(=정말 반쪽이었다).
            fill = {mp[j] + 1: r[j + 1] for j in mp if r[j + 1] is not None
                    and (mp[j] + 1 >= len(br) or br[mp[j] + 1] is None)}
            old_sum = sum(abs(v) for v in br[1:] if v)
            new_sum = old_sum + sum(abs(v) for v in fill.values())
            ai_sum = sum(abs(v) for v in r[1:] if v)          # AI 한 줄은 검산(합 = 총매출)을 통과한 값이다
            # 채운 합이 AI 합과 맞아야 한다 — CAT 은 'ME&T 합계' 칸 위에 건설·자원·에너지를 채워 두 배가 됐다
            if fill and new_sum > 1.4 * old_sum and 0.9 * ai_sum <= new_sum <= 1.1 * ai_sum:
                i = next(i for i, x in enumerate(rows) if x[0] == br[0])
                row = list(rows[i]) + [None] * (len(names) + 1 - len(rows[i]))
                for jj, v in fill.items():
                    row[jj] = v
                rows[i] = row
                n += 1
            continue
        tot = sum(abs(v) for v in r[1:] if v)
        if tot and sum(abs(r[j + 1]) for j in mp if r[j + 1]) < tot * 0.5:
            continue                                      # 그 분기 값 대부분이 짝 없는 이름 — 다른 기준의 표라 안 섞는다
        new = [r[0]] + [None] * len(names)
        for j, an in enumerate(anames):
            v = r[j + 1]
            if v is None:
                continue
            if j in mp:
                new[mp[j] + 1] = v
            else:
                if j not in extra:
                    extra[j] = len(names)
                    names.append(an)
                    rows = [list(x) + [None] for x in rows]
                    new.append(None)
                new[extra[j] + 1] = v
        if any(v for v in new[1:]):
            rows.append(new + [None] * (len(names) + 1 - len(new)))
            n += 1
    rows = [x + [None] * (len(names) + 1 - len(x)) for x in rows]
    return (dict(base, names=names, pts=sorted(rows, key=lambda x: x[0])), n) if n else (base, 0)


AI_SEG_REC = {}
AI_POST = [0, 0]


def load_ai_fill():
    raw = {}
    for f in ["ai_fill.json"] + sorted(x.name for x in (HERE / "data").glob("ai_fill_s*.json")):   # 갈래마다 제 파일
        for k, v in (_read_stocks(f).get("stocks") or {}).items():
            have = raw.setdefault(k, {})
            for kind, d in v.items():
                if kind == "oc":
                    for kk, lst in d.items():
                        have.setdefault("oc", {}).setdefault(kk, []).extend(lst)
                else:
                    have.setdefault(kind, {}).update(d)
    nseg = ngeo = nord = 0
    def canon(spans):
        """같은 회사 안에서 같은 뜻의 두 표기(TW·Taiwan, US·United States)를 먼저 나온 이름 하나로."""
        first = {}
        out = {}
        for sp_, row in sorted(spans.items()):
            nr = {}
            for n, x in row.items():
                c = seg_ko(n) or n
                nm = first.setdefault(c, n)
                nr[nm] = nr.get(nm, 0) + x
            out[sp_] = nr
        return out

    def fits(k, qs, kind):
        """되돌린 분기의 합이 우리 분기 매출과 맞는 칸만 — 지역은 3% 안, 사업부는 상계 전 총액이 있어 0.97~1.6배."""
        pts = [p for p in (FIN.get(k) or {}).get("points") or [] if p.get("end") and p.get("rev")]
        keep = {}
        for e, row in qs.items():
            d = date.fromisoformat(e)
            p = min(pts, key=lambda q: abs((date.fromisoformat(q["end"]) - d).days), default=None)
            if not p or abs((date.fromisoformat(p["end"]) - d).days) > 12:
                continue
            r = sum(row.values()) / p["rev"]
            if (0.97 <= r <= 1.03) if kind == "geo" else (0.97 <= r <= 1.6):
                keep[e] = row
        return keep

    for k, v in raw.items():
        for kind, store, ax in (("seg", SEG, None), ("geo", GEO, "지역")):
            if not v.get(kind):
                continue
            rec = _as_rec(fits(k, _decum(_jp_spans(canon(v[kind]))), kind), "지역" if ax else "사업부")
            if not rec:
                continue
            if not ax:
                rec.pop("axis", None)
                if SEG.get(k, {}).get("axis"):
                    rec["axis"] = SEG[k]["axis"]
            if kind == "seg":
                AI_SEG_REC[k] = rec
            got, n = _ai_fill_one(store.get(k), rec)
            if n:
                store[k] = got
                if kind == "seg":
                    nseg += n
                else:
                    ngeo += n
        # 수주 — 두 공시가 같은 기간에 같은 값(1% 안)을 줄 때만. 일본의 수주고·잔고는 load_ord_jp 가 누계째 합쳤다
        oc = {a: b for a, b in (v.get("oc") or {}).items() if not k.startswith("jp:") or a.startswith("rpo|")}
        conf = {}
        for key, vals in oc.items():
            vals = [x for x in vals if x]
            if any(abs(a - b) <= 0.01 * max(a, b) for i, a in enumerate(vals) for b in vals[i + 1:]):
                conf[key] = sorted(vals)[len(vals) // 2]
        if not conf:
            continue
        oh = {e: r["v"] for e, r in _decum(_jp_spans({kk[3:]: x for kk, x in conf.items() if kk.startswith("oh|")})).items()
              if r.get("v")}
        ob = {kk[3:]: x for kk, x in conf.items() if kk.startswith("ob|")}
        rp = {kk[4:]: x for kk, x in conf.items() if kk.startswith("rpo|")}
        cols = [(n, d) for n, d in (("수주고", oh), ("수주잔고", ob), ("수주잔고(RPO)", rp)) if len(d) >= 2]
        if not cols:
            continue
        base = ORD.get(k)
        if not base:
            ends = sorted({e for _n, d in cols for e in d})
            ORD[k] = {"names": [n for n, _d in cols], "pts": [[e] + [d.get(e) for _n, d in cols] for e in ends]}
            nord += len(ends)
            continue
        for n, d in cols:
            if n not in base["names"]:
                base["names"].append(n)
                for r in base["pts"]:
                    r.append(None)
            j = base["names"].index(n) + 1
            have = {r[0]: r for r in base["pts"]}
            for e, x in d.items():
                r = have.get(e) or next((rr for rr in base["pts"]
                                         if abs((date.fromisoformat(rr[0]) - date.fromisoformat(e)).days) <= 20), None)
                if r is None:
                    r = [e] + [None] * len(base["names"])
                    base["pts"].append(r)
                    have[e] = r
                if r[j] is None:
                    r[j] = x
                    nord += 1
            base["pts"].sort(key=lambda r: r[0])
    if raw:
        print(f"  AI 빈칸 메우기: 사업부 {nseg:,}칸 · 지역 {ngeo:,}칸 · 수주 {nord:,}칸")
    # **옛 분기 이력(XBRL·JPX 보관소 — 이미 받아 둔 공짜 자료)도 같은 길로 빈칸에 넣는다(11/10).** load_seg 의 splice·prepend_old 는
    # 이름이 다르면(개편 전 기준) 뼈대 **안쪽** 빈칸을 못 채웠다 — AMD 2Q21 은 XBRL 이력에 있는데 화면이 비어, AI 가 같은 공시를
    # 글로 다시 읽고 있었다(회원님: "그냥 물어보면 토큰도 안 쓰고 바로 나오는데 그 원리대로 하라"). 검산(fits)·빈칸만 채우기는 AI 값과 같다.
    nh = nhg = 0
    for name in sorted(p.name for p in (HERE / "data").glob("segments_hist_*_s*.json")):
        hj = _read_stocks(name)
        recs = list((hj.get("stocks") or {}).items()) + [(k0, v) for k0, lst in (hj.get("more") or {}).items() for v in lst]
        for k0, v in recs:
            k = k0 if ":" in k0 else "us:" + k0
            rows = {str(r[0]): {n: x for n, x in zip(v.get("names") or [], r[1:]) if x}
                    for r in v.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))}
            # **지역 이력은 지역 그림의 빈칸에만**(12/24): 축을 안 보고 넣어, 사업부가 따로 있는 회사(DNOW)의 그림에 '미국·캐나다·해외' 줄이 섞이거나
            # 분기가 더 많다는 까닭으로 사업부 그림을 통째로 밀어냈다.
            geo = _is_geo(v) and bool(SEG.get(k)) and not _is_geo(SEG[k])
            rec = _as_rec(fits(k, {e: row for e, row in rows.items() if len(row) >= 1}, "geo" if geo else "seg"), "지역" if geo else "사업부")
            if not rec:
                continue
            if not geo:
                rec.pop("axis", None)
            box = GEO if geo else SEG
            got, n = _ai_fill_one(box.get(k), rec)
            if n:
                box[k] = got
                nh, nhg = nh + n * (not geo), nhg + n * geo
    if nh or nhg:
        print(f"  옛 분기 이력으로 화면 빈칸을 채움: 사업부 {nh:,}칸 · 지역 {nhg:,}칸")


# ── 부문 이름 한글 표기 ──────────────────────────────────────────
# 사전은 markets.py 에 있다(SEG_KO_*). **낱말 단위로 전부 아는 이름만** 옮기고
# 한 낱말이라도 모르면 원문을 그대로 둔다 — 반쪽 번역이 원문보다 더 헷갈리고,
# 억지 음차·한자음 지어 읽기는 회사 이름과 같은 이유로 금지다.
_SEG_CJK_KEYS = sorted(SEG_KO_CJK, key=len, reverse=True)
_SEG_EN_WORD = re.compile(r"[A-Za-z0-9&,\-./·'()% ]+")
_CJK_LEFT = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff01-\uff60]")
_SEG_JUNK = re.compile(r"[、。◎「」]|第$|^自\d{4}年|割合|に関しては")


try:
    # 일·중 부문 이름 통짜 번역(10/29, 6,794개 — 뜻으로 옮겼다, 한자음으로 읽지 않았다).
    # 사전·토막 치환이 못 옮긴 이름만 여기서 찾는다. 새 이름은 원문으로 남으니 모이면 또 옮긴다.
    SEG_KO_FILE = json.loads((HERE / "data" / "seg_ko.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    SEG_KO_FILE = {}
# payload 뒤쪽에 싣는 것(상세창·스크리너 자료). 화면은 이 앞까지만 오면 먼저 뜬다 — docs/notes/screen.md 「빨리 열기」
LATE_KEYS = ("fin", "seg", "sop", "geo", "ann", "sur", "holders", "desc", "descKo", "ord", "briefs", "fcst", "px", "board",
             "qa", "conf", "acq", "segNone", "geo2", "geoy", "kpi", "gpKr")


def split_payload(p):
    """차례만 바꾼다: 캘린더·검색에 쓰는 것 → "split":1 → LATE_KEYS. 내용은 그대로라 서버(realtime)·es_chart 는 예전처럼 읽는다.
    fin0 = 오늘 앞뒤 2주 회사의 「발표됨」 표시(doneInfo·haveNumbers)에 쓰는 두 칸만."""
    day = datetime.strptime(p["today"], "%Y-%m-%d")
    lo, hi = ((day + timedelta(days=n)).strftime("%Y-%m-%d") for n in (-14, 14))
    fin0 = {}
    for r in p["rows"]:
        f = p["fin"].get(f"{r[9]}:{r[1]}")
        if f and lo <= r[0] <= hi:
            x = {"last": f["last"]} if f.get("last") else {}
            if (f.get("eps") or {}).get("done"):
                x["eps"] = {"done": f["eps"]["done"]}
            if x:
                fin0[f"{r[9]}:{r[1]}"] = x
    out = {k: v for k, v in p.items() if k not in LATE_KEYS}
    return {**out, "fin0": fin0, "split": 1, **{k: p[k] for k in LATE_KEYS if k in p}}


def write_guide_site():
    """상세창 「가이던스 변천」 자료 — data/guide_site.json (상세창을 열 때만 받는다, 페이지를 무겁게 안 하려고).
    일본: data/guidance_hist_jp.json(결산단신 이력 스냅샷) + 서버가 결산단신마다 쌓은 것.
    미국: 서버가 실적 보도자료의 연간 전망을 읽어 쌓은 것. 값은 [매출, 영업이익, 순이익(일본)·EPS(미국)]."""
    out = {}
    site, src = HERE / "data" / "guide_site.json", HERE / "data" / "guide_src.json"
    if RT_URL and not rtget.due() and site.exists():
        return                                                   # 매번 받지 않는다 — 지난번 guide_site.json 을 그대로 쓴다
    # 서버 것이 지난번과 같으면 몸통 없이 304 → 지난번 guide_site.json 그대로(12/29 — 하루 몇 번 안 바뀌는데 하루 180번 · 230MB 를 받아 갔다).
    # guide_site.json 은 받은 것을 고쳐 적은 것이라 받은 바이트의 md5(raw)를 guide_src.json 에 따로 적는다. 옛 스냅샷(seed)·만드는 규칙(v)이
    # 바뀌었거나 guide_site.json 이 그때 그 파일이 아니면(out — 워크플로 병합이 한쪽만 집은 경우) 안 묻고 다 받아 다시 만든다.
    key = {"v": 1, "seed": rtget.file_md5(HERE / "data" / "guidance_hist_jp.json")}      # 아래에서 만드는 법을 고치면 v 를 올린다
    try:
        was = json.loads(src.read_text(encoding="utf-8"))
        tag = was["raw"] if {k: was.get(k) for k in key} == key and was.get("out") == rtget.file_md5(site) else ""
    except (OSError, ValueError, KeyError, AttributeError):
        tag = ""
    try:
        seed = json.loads((HERE / "data" / "guidance_hist_jp.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seed = {}
    for code, v in seed.items():
        out["jp:" + code] = {fy: dict(st) for fy, st in v.items()}
    srv, got = {}, ""
    if RT_URL:
        try:
            srv, got = rtget.get_tagged(RT_URL + "/api/guide", tag, timeout=90)   # 2017년치부터 쌓여 커졌다 — 20초로는 못 받았다
            if srv is None:
                return                                           # 304 — 지난번에 만든 그대로다
        except Exception as e:                                    # noqa: BLE001
            print(f"  ! 실시간 서버 가이던스 받기 실패: {e} — 지난번 guide_site.json 을 그대로 둔다")
            if (HERE / "data" / "guide_site.json").exists():
                return
    for mkt in ("jp", "us"):
        for code, v in (srv.get(mkt) or {}).items():
            for fy, st in (v or {}).items():
                if fy != "none" and isinstance(st, dict):
                    out.setdefault(f"{mkt}:{code}", {}).setdefault(fy, {}).update(st)
    for code, v in (srv.get("q") or {}).items():               # 연간 대신 다음 분기(누계) 예상만 내는 회사 — 분기 가이던스 vs 실제
        if v:
            out.setdefault(f"jp:{code}", {})["_q"] = v
    for code, v in (srv.get("r") or {}).items():               # 결산단신 사이의 업적예상 수정 공시 — {결산기: [[공시일, 값]]}
        if v:
            out.setdefault(f"jp:{code}", {})["_r"] = v

    def rnd(x):
        return None if x is None else round(x, 2) if abs(x) < 1000 else int(round(x))
    out = {k: {fy: (st if fy in ("_q", "_r") else {s: [rnd(x) for x in (vals or [])] for s, vals in st.items()}) for fy, st in v.items()}
           for k, v in out.items() if v}
    site.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if got:                                                      # 서버에서 못 받아 옛 스냅샷만으로 만든 것은 적지 않는다
        src.write_text(json.dumps({**key, "raw": got, "out": rtget.file_md5(site)}), encoding="utf-8")
    print(f"  가이던스 변천: 일본 {sum(k.startswith('jp:') for k in out)} · 미국 {sum(k.startswith('us:') for k in out)}")


# 새로 생긴 부문 이름 — 실시간 서버가 AI 로 옮겨 /api/segko 로 준다(研究開発支援事業 같은 새 이름이 원문으로 남지 않게).
if RT_URL:
    try:
        _extra = rtget.get_json(RT_URL + "/api/segko", timeout=15, have=HERE / "data" / "seg_ko_extra.json")
        if isinstance(_extra, dict) and _extra:                   # 서버가 준 바이트 그대로 둔다 — 다음엔 같으면 304(ETag)
            (HERE / "data" / "seg_ko_extra.json").write_text(json.dumps(_extra, ensure_ascii=False), encoding="utf-8")
    except Exception as _e:                                       # noqa: BLE001
        print(f"  ! 부문 이름 번역 받기 실패: {_e}")
try:
    for _k, _v in json.loads((HERE / "data" / "seg_ko_extra.json").read_text(encoding="utf-8")).items():
        SEG_KO_FILE.setdefault(_k, _v)
except (OSError, ValueError):
    pass
try:                                                             # 사업부 채우기로 새로 들어온 일본어 이름 — 세션에서 한 번에 옮겨 둔 것(11/15).
    for _k, _v in json.loads((HERE / "data" / "seg_ko_fill.json").read_text(encoding="utf-8")).items():      # 서버가 seg_ko_extra 를 덮어써도 남는다
        if SEG_KO_FILE.get(_k, _k) == _k:                        # 서버가 원문 그대로 돌려준 이름(KAPPACREATE)은 여기 옮겨 둔 것으로
            SEG_KO_FILE[_k] = _v
except (OSError, ValueError):
    pass
try:                                                             # 홍콩 사업부 이름(동화순 중국어) — hk_seg_records 를 고치며 새로 뜬 이름을 한 번에 옮긴 것(12/24)
    for _k, _v in json.loads((HERE / "data" / "seg_ko_hk.json").read_text(encoding="utf-8")).items():
        SEG_KO_FILE.setdefault(_k, _v)
except (OSError, ValueError):
    pass


ISO_KO = {   # 지역 축 나라 코드 -> 한글(미국 주 약자 CO·CA·PA·IN·ID·MT·AR·LA·GA·DE·MA 등과 겹치는 것은 일부러 뺐다)
    "EC": "에콰도르", "IT": "이탈리아", "RU": "러시아", "ES": "스페인", "PL": "폴란드", "ZA": "남아프리카공화국", "NO": "노르웨이",
    "PH": "필리핀", "LU": "룩셈부르크", "AE": "아랍에미리트", "CR": "코스타리카", "TT": "트리니다드토바고", "CL": "칠레",
    "TH": "태국", "PT": "포르투갈", "JM": "자메이카", "BS": "바하마", "BB": "바베이도스", "SK": "슬로바키아", "HU": "헝가리",
    "EG": "이집트", "NZ": "뉴질랜드", "PE": "페루", "AT": "오스트리아", "DK": "덴마크", "GR": "그리스", "CZ": "체코",
    "RO": "루마니아", "VN": "베트남", "VG": "영국령 버진아일랜드", "PR": "푸에르토리코", "GB": "영국", "UK": "영국", "FR": "프랑스",
    "JP": "일본", "CN": "중국", "KR": "한국", "TW": "대만", "HK": "홍콩", "SG": "싱가포르", "MX": "멕시코", "BR": "브라질",
    "AU": "호주", "NL": "네덜란드", "CH": "스위스", "SE": "스웨덴", "BE": "벨기에", "IE": "아일랜드", "IL": "이스라엘",
    "TR": "튀르키예", "SA": "사우디아라비아", "QA": "카타르", "KW": "쿠웨이트", "MY": "말레이시아", "NG": "나이지리아",
    "KE": "케냐", "FI": "핀란드", "UA": "우크라이나", "KZ": "카자흐스탄", "DO": "도미니카공화국",
    "GT": "과테말라", "HN": "온두라스", "SV": "엘살바도르", "UY": "우루과이", "BO": "볼리비아", "PY": "파라과이",
}


def seg_ko(name):
    """부문 이름 -> 한글. 확신이 없으면 원문 그대로."""
    name = (name or "").strip()
    hit = SEG_KO_FULL.get(name) or SEG_KO_FILE.get(name)
    if hit:
        return hit
    if _SEG_EN_WORD.fullmatch(name):
        # 영어: 구(2~3낱말)부터 길게 맞춘다. 하나라도 모르면 원문.
        words = name.replace(",", " ").split()
        out, i = [], 0
        while i < len(words):
            for n in (3, 2, 1):
                phrase = " ".join(words[i:i + n]).lower()
                if len(words[i:i + n]) == n and phrase in SEG_KO_EN:
                    ko = SEG_KO_EN[phrase]
                    if ko:
                        out.append(ko)
                    i += n
                    break
            else:
                return name
        # 같은 말이 잇달아 나오면 하나로 줄인다 — 'Geographic Areas' 처럼
        # 두 낱말이 같은 한글로 옮겨지는 경우가 있다('지역 지역').
        squeezed = [w for i, w in enumerate(out) if i == 0 or w != out[i - 1]]
        got = " ".join(squeezed).strip()
        return got or name
    # 일본어·중국어: 아는 토막을 길게부터 치환. 가나·한자가 남으면 원문.
    t = name
    for k in _SEG_CJK_KEYS:
        if k in t:
            t = t.replace(k, SEG_KO_CJK[k])
    if _CJK_LEFT.search(t):
        return name
    t = re.sub(r"\s+", " ", t).strip(" ·&")
    return t or name




_LEAD = re.compile(r"^([^.。]{1,30})[.。]\s+(?=\S)")
_NAME_SUF = re.compile(r"(홀딩스|그룹|지주|주식회사|㈜|HD|홍콩 상장분|DR|\s|[()（）·\-&.,])")
_LEAD_NOT_NAME = {"철강", "리튬", "페인트", "사모펀드", "사모펀드·보험", "연금(어뉴이티)·생명보험사", "운동화·운동복",
                  "인쇄회로기판(PCB)", "장기요양보험", "하드디스크(HDD)"}


def drop_name_lead(desc, names):
    """사업 설명 첫머리의 회사 이름을 뗀다 — 「산리오. 헬로키티 캐릭터 라이선스.」 → 「헬로키티 캐릭터 라이선스.」
    (회원님 11/03: 제목에 이름이 있는데 설명에 또 쓸 필요 없다). 첫 문장이 화면 이름과 맞거나, 띄어쓰기 없는 한 낱말이면
    이름으로 본다 — 그런 꼴인데 내용인 것(「철강.」 「하드디스크(HDD).」)은 `_LEAD_NOT_NAME` 에 손으로 적었다."""
    m = _LEAD.match(desc or "")
    if not m:
        return desc
    first = m.group(1).strip()
    if first in _LEAD_NOT_NAME or len(first) > 24:
        return desc
    rest = desc[m.end():]
    if " " not in first:
        return rest
    a = _NAME_SUF.sub("", re.sub(r"\(.*?\)", "", first)).lower()
    for n in names:
        b = _NAME_SUF.sub("", n or "").lower()
        if b and len(a) >= 2 and (a in b or b in a):
            return rest
    return desc


def load_px(keys):
    """주가 요약(scrape_px.py → data/px_s*.json) -> {열쇠: [r1, r3, r6, r12, d13, d52, dall, RS]}. RS 는 2×3개월+6개월+1년 수익률의
    전 종목 백분위(1~99) — 시장을 가리지 않고 한 줄에 세운다(회원님 11/03 스크리너)."""
    px = {}
    for f in sorted((HERE / "data").glob("px_s*.json")):
        try:
            px.update(json.loads(f.read_text(encoding="utf-8")).get("px", {}))
        except (OSError, ValueError):
            pass
    newest = max((v[0] for v in px.values()), default="")
    px = {k: v for k, v in px.items() if k in keys and v[0] >= (date.fromisoformat(newest[:10]) - timedelta(days=10)).isoformat()} if newest else {}
    sc = {k: 2 * v[3] + (v[4] or 0) + (v[5] or 0) for k, v in px.items() if v[3] is not None}
    order = sorted(sc, key=sc.get)
    rs = {k: max(1, min(99, int(i * 99 / max(1, len(order) - 1)) + 1)) for i, k in enumerate(order)}
    return {k: v[2:9] + [rs.get(k)] for k, v in px.items()}


JP_SEC_SAME = {"식품": "식료품", "자동차": "운송용기기", "情報通信": "정보·통신", "비철금속제품": "비철금속", "섬유": "섬유제품",
               "기타제조": "기타제품", "요업": "유리·토석제품"}


def _trend(cl, n, slope=4):
    """이평선 위·상승 1, 아래·하락 -1, 엇갈림 0 (자료 모자라면 None)."""
    if len(cl) < n + slope:
        return None
    ma = sum(cl[-n:]) / n
    ma0 = sum(cl[-n - slope:-slope]) / n
    return 1 if cl[-1] > ma and ma > ma0 else -1 if cl[-1] < ma and ma < ma0 else 0


def _ma(cl, n):
    return [round(sum(cl[i - n + 1:i + 1]) / n, 2) if i >= n - 1 else None for i in range(len(cl))]


def load_qa(keys):
    """컨콜 탭이 있는 종목 → 최신 분기(예 '3Q26'). 알맹이는 data/qa/jp_<코드>.json 에 두고 탭을 열 때만 받는다(12/11)
    — index.html 에 싣지 않는다(회사마다 수십 KB, 분기마다 쌓인다)."""
    out = {}
    for p in sorted((HERE / "data" / "qa").glob("*.json")):
        m = re.fullmatch(r"(jp|us|hk|kr|eu)_([0-9A-Z.\-]+)", p.stem)
        if not m:
            continue
        k = f"{m.group(1)}:{m.group(2)}"
        if k not in keys:
            continue
        try:
            ev = json.loads(p.read_text(encoding="utf-8")).get("events") or []
        except ValueError:
            continue
        if ev:
            out[k] = ev[0]["q"]
    return out


def load_conf(keys):
    """콘퍼런스 정리가 있는 종목(12/28, conf_us.py). 알맹이는 잠근 data/conf/us_<코드>.txt — 컨콜 탭에서 「콘퍼런스」를 누를 때만 받는다."""
    out = {}
    for p in sorted((HERE / "data" / "conf").glob("us_*.txt")):
        k = "us:" + p.stem[3:]
        if k in keys:
            out[k] = 1
    return out


def load_board(packed):
    """시장 현황판(회원님 11/03) — 나라마다 지수·ETF 타일 + 우리 종목으로 만든 업종 지수(시총 가중) 타일.
    주가는 scrape_px.py 의 2년 주봉(w)·ETF 일봉(etf). 타일 = 2년 주봉 선(첫 주 = 100) + 30주선 + 일·주·월 추세 + 1·3개월 수익률."""
    import scrape_px
    w, etf = {}, {}
    for f in sorted((HERE / "data").glob("px_s*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            w.update(d.get("w", {}))
            etf.update(d.get("etf", {}))
        except (OSError, ValueError):
            pass
    if not w and not etf:
        return []
    cap, sec = {}, {}
    for p in packed:
        k = p[9] + ":" + p[1]
        cap[k] = max(cap.get(k, 0), p[11] or 0)
        if p[5]:
            sec[k] = JP_SEC_SAME.get(p[5], p[5]) if p[9] == "jp" else p[5]

    name = {}
    for p in packed:
        name.setdefault(p[9] + ":" + p[1], p[2])
    # 미국 섹터 ETF 의 주요 구성 종목(GICS 기준, 손으로 적은 명단). 나스닥 업종 분류는 ETF 와 너무 달라서(유틸리티에 웨이스트매니지먼트,
    # 필수소비재에 소니) 못 쓴다. 비중 = 이 명단 안의 시총 비중(ETF 공식 비중 아님 — 운용사 보유 파일은 이 환경에서 못 받음, 11/22).
    US_SET = {k: v.split() for k, v in {
        "XLK": "NVDA AAPL MSFT AVGO ORCL PLTR AMD CSCO IBM CRM MU INTU NOW QCOM TXN AMAT LRCX KLAC ADBE ANET ADI PANW APH",
        "XLC": "GOOGL META NFLX TMUS DIS T VZ CMCSA TTWO CHTR WBD OMC LYV",
        "XLY": "AMZN TSLA HD MCD BKNG TJX LOW SBUX NKE ORLY MAR CMG ABNB GM F HLT RCL AZO ROST DHI",
        "XLP": "WMT COST PG KO PM PEP MO MDLZ CL MNST TGT KMB KDP KR GIS STZ HSY KHC SYY ADM",
        "XLV": "LLY JNJ ABBV UNH MRK ABT TMO ISRG AMGN BSX GILD DHR PFE SYK VRTX MDT BMY CVS ELV CI MCK HCA REGN ZTS",
        "IBB": "GILD AMGN VRTX REGN ALNY INSM BIIB MRNA NTRA ILMN BMRN INCY UTHR EXEL ARGX BNTX",
        "XLF": "BRK.B JPM V MA BAC WFC GS MS AXP SCHW C SPGI BLK PGR CB MRSH ICE CME COF PYPL",
        "XLI": "GE CAT RTX UBER GEV BA HON UNP ETN DE LMT ADP PH TT WM GD MMM NOC UPS CTAS EMR CSX ITW FDX",
        "ITA": "GE RTX BA LMT GD NOC HWM TDG AXON LHX TXT HEI CW",
        "XLE": "XOM CVX COP WMB EOG KMI PSX MPC SLB OKE VLO OXY BKR FANG TRGP EQT",
        "XLB": "LIN SHW ECL APD NEM FCX CTVA DD NUE VMC MLM DOW PPG IP SW BALL STLD",
        "XLU": "NEE SO DUK CEG VST AEP SRE D EXC PEG XEL ETR PCG ED WEC NRG",
        "SMH": "NVDA TSM AVGO AMD ASML QCOM TXN MU AMAT LRCX KLAC INTC ADI MRVL SNPS CDNS NXPI MCHP MPWR",
        "IGV": "MSFT ORCL PLTR CRM INTU NOW ADBE PANW CRWD APP SNPS CDNS ADSK FTNT WDAY ROP MSTR TEAM DDOG",
        "GDX": "NEM AEM B WPM FNV GFI KGC AU RGLD PAAS AGI",
        "ARKK": "TSLA COIN ROKU HOOD PLTR SHOP RBLX CRSP TEM AMD",
    }.items()}

    def leaders(keys, n=3):
        """업종을 끌고 가는 대표 기업 — 시총 큰 순 셋: [이름, 업종 안 시총 비중 %, 3개월 수익률 %, 키]."""
        ks = [k for k in set(keys) if cap.get(k)]
        tot = sum(cap[k] for k in ks)
        out = []
        for k in sorted(ks, key=lambda k: -cap[k])[:n]:
            cl = (w.get(k) or [None, []])[1]
            r3 = round((cl[-1] / cl[-14] - 1) * 100, 1) if len(cl) > 14 and cl[-14] else None
            out.append([name.get(k, k.split(":")[1]), round(cap[k] / tot * 100), r3, k])
        return out

    def us_keys(sym):
        return ["us:" + t for t in US_SET.get(sym, [])]

    def weekly_of_daily(pts):
        by = {}
        for d, c in pts:
            y, wn, _ = date.fromisoformat(d).isocalendar()
            by[(y, wn)] = c
        return [by[k] for k in sorted(by)][-105:]

    def rs_of(t, wk, bwk):
        """업종 순위표(회원님 11/22: "주도 섹터·꼬라박는 섹터를 RS 로, 하락 초입인지 마무리인지").
        RS 선 = 업종 ÷ 지수(주봉, 끝을 맞춰 겹치는 구간만). 강도 = 3개월 지수 대비, 방향 = 최근 1개월 지수 대비.
        st: lead 주도 · fade 주도였는데 꺾임 · fall 하락 진행 · turn 바닥 다지기. wb: 30주선 위(+)/아래(-) 몇 주째."""
        n = min(len(wk), len(bwk))
        if n < 40:
            return
        a, b = wk[-n:], bwk[-n:]
        rs = [x / y for x, y in zip(a, b) if y]
        if len(rs) < 40:
            return
        g = lambda k: round((rs[-1] / rs[-1 - k] - 1) * 100, 1)
        t["q1"], t["q3"], t["q6"] = g(4), g(13), g(26)
        tail = rs[-52:]
        t["rs"] = [round(v / tail[0] * 100, 1) for v in tail]
        m, p = t["m"], t["p"]
        above, wb = p[-1] > (m[-1] or 0), 0
        for i in range(len(p) - 1, -1, -1):
            if m[i] is None or (p[i] > m[i]) != above:
                break
            wb += 1
        t["wb"] = wb if above else -wb
        rs10 = sum(rs[-10:]) / 10                              # RS 선이 10주 평균보다 위면 '최근 상대 강해지는 중'
        up = rs[-1] >= rs10 and t["q1"] >= 0
        t["st"] = ("lead" if up else "fade") if t["q3"] >= 0 else ("turn" if up else "fall")

    def tile(name, sub, wk, daily=None, bench3=None, extra=None, bwk=None):
        if len(wk) < 40:
            return None
        base = wk[0]
        pts = [round(c / base * 100, 2) for c in wk]
        r = lambda n: round((wk[-1] / wk[-1 - n] - 1) * 100, 1) if len(wk) > n and wk[-1 - n] else None
        t = {"n": name, "s": sub, "p": pts, "m": _ma(pts, 30), "r1": r(4), "r3": r(13),
             "d52": round((1 - wk[-1] / max(wk[-52:])) * 100, 1),
             "b": [_trend([c for _, c in daily], 50) if daily else None, _trend(wk, 30), _trend(wk, 43)]}
        if bench3 is not None and t["r3"] is not None:
            t["rel"] = round(t["r3"] - bench3, 1)
        if extra:
            t.update(extra)
        if bwk:
            rs_of(t, wk, bwk)
        return t

    out = []
    for mkt in ("us", "jp", "hk"):
        lst = scrape_px.ETFS[mkt]
        bw = weekly_of_daily(etf[lst[0][0]]) if lst[0][0] in etf else []
        b3 = round((bw[-1] / bw[-14] - 1) * 100, 1) if len(bw) > 14 else None
        tiles = []
        for sym, nm in lst:
            if sym in etf:
                t = tile(nm, sym.replace(".T", "").replace(".HK", ""), weekly_of_daily(etf[sym]), etf[sym], b3, bwk=bw)
                if t:
                    t["idx"] = 1 if sym in [x[0] for x in lst[:4 if mkt == "us" else 3]] else 0
                    if mkt == "us" and sym in US_SET:
                        t["ld"] = leaders(us_keys(sym))
                    tiles.append(t)
        if mkt != "us":                                       # 미국 업종은 섹터 ETF 가 더 잘게 갈라 준다
            groups = {}
            for k, v in w.items():
                if k.startswith(mkt + ":") and sec.get(k) and cap.get(k):
                    groups.setdefault(sec[k], []).append(k)
            for g, ks in groups.items():
                keys = None
                ser = []
                for k in ks:
                    d0, cl = w[k]
                    if len(cl) < 100:
                        continue
                    ser.append((cap[k], cl[-100:]))
                if len(ser) < 6:
                    continue
                tot = sum(c for c, _ in ser)
                idx = [sum(c * cl[i] / cl[-1] for c, cl in ser) / tot for i in range(100)]
                t = tile(g, "", idx, None, b3, {"c": len(ser), "f": [mkt, g], "ld": leaders(ks)}, bwk=bw)
                if t:
                    tiles.append(t)
        tiles.sort(key=lambda t: (-t.get("idx", 0), -(t.get("rel") if t.get("rel") is not None else -1e9)))
        if tiles:
            out.append({"m": mkt, "t": tiles})
    return out


def load_acq(fin_packed):
    """미국 인수 확인(scrape_acq_us.py) -> {us:티커: [[분기, 인수 지출 달러]]}. 매출이 전년비 +35%·직전 분기 대비 +25% 뛴 분기에
    그 분기나 직전 분기의 '사업 인수 지출'이 직전 1년 매출의 15% 를 넘을 때만(회원님 11/03 닥터페퍼 JDE Peet's)."""
    try:
        st = json.loads((HERE / "data" / "acq_us.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        return {}
    out = {}
    for t, rec in st.items():
        q, raw, pk = rec.get("q") or {}, FIN.get("us:" + t) or {}, fin_packed.get("us:" + t) or {}
        pts = [p for p in (raw.get("points") or []) if p.get("rev") and p.get("end")]
        lab = {round(p[1]): p[0] for p in (pk.get("points") or []) if p[1]}
        if not q or len(pts) < 5:
            continue

        def spent(end):
            d0 = date.fromisoformat(end)
            return sum(v for e, v in q.items() if abs((date.fromisoformat(e) - d0).days) <= 20)
        for i in range(4, len(pts)):
            p, pq, y = pts[i], pts[i - 1], pts[i - 4]
            if not (y["rev"] > 0 and pq["rev"] > 0 and p["rev"] / y["rev"] >= 1.35 and p["rev"] / pq["rev"] >= 1.25):
                continue
            amt = spent(p["end"]) + spent(pq["end"])
            if amt >= 0.15 * sum(x["rev"] for x in pts[i - 4:i]) and round(p["rev"]) in lab:
                out.setdefault("us:" + t, []).append([lab[round(p["rev"])], amt])
    return out


HK_NOT_RESULT = re.compile(r"CONVEN|CONFERENCE CALL|BRIEFING|WEBCAST|DATE OF BOARD MEETING|BOARD MEETING|NOTIFICATION OF|SUBSIDIARY", re.I)


def dedupe_moved(rows):
    """**날짜를 옮긴 회사가 두 번 서지 않게** — 같은 회사 · 같은 결산기가 20일 안에 두 줄이면 하나만 남긴다(11/04: 미국 46곳).
    나스닥은 앞날을 여섯 시간마다 다시 받지만 지나간 날은 굳히므로, 예정일이 지난 뒤 회사가 날짜를 옮기면 옛 줄이 남았다.
    실제 공시 시각이 있는 줄(정확도 1)을 먼저, 없으면 가장 늦게 잡힌(=가장 새로 다시 잡은) 날을 남긴다."""
    by = {}
    for r in rows:
        by.setdefault((r[1], r[3]), []).append(r)
    drop = set()
    stale = 0
    for (code, fy), rs in by.items():
        if len(rs) < 2 or not fy:
            continue
        rs = sorted(rs, key=lambda r: r[0])
        per = _nq_period(fy)
        done = {x.get("period") for x in ((FIN.get("us:" + str(code)) or {}).get("eps") or {}).get("done") or []}
        for a_, b_ in zip(rs, rs[1:]):
            if (date.fromisoformat(b_[0]) - date.fromisoformat(a_[0])).days > 20:
                # **이미 낸 분기를 나스닥이 몇 주 뒤에 또 세운 줄**(12/17 회원님 "왜 자꾸 날짜를 틀리냐" 점검: 트립닷컴 11/16·12/01,
                # 캐네디언솔라 11/12·12/03, 브루어 11/16·12/08 …). 나스닥 EPS 이력에 그 분기 실제치가 이미 있으면 뒷줄을 뺀다.
                # 실제치가 없으면 둔다 — 10-Q 를 미룬 회사(허브그룹 NT 10-Q)는 정말 늦게 발표한다.
                if per and per in done:
                    drop.add(id(b_))
                    stale += 1
                continue
            ka, kb = (a_[14] == 1), (b_[14] == 1)
            loser = a_ if (kb and not ka) or (ka == kb) else b_
            drop.add(id(loser))
    if drop:
        print(f"  us: 날짜를 옮긴 회사의 옛 줄 {len(drop) - stale:,}건 · 이미 낸 분기를 다시 세운 줄 {stale:,}건 뺌")
    return [r for r in rows if id(r) not in drop]


def drop_reported(rows):
    """**이미 실적을 낸 분기에 나스닥이 뒤늦은 날짜를 붙인 줄을 뺀다**(회원님 12/17 "날짜 이거 앞으로도 좀 개선해야").
    줄이 하나뿐이라 dedupe_moved 에 안 걸리던 것: 어치브라이프사이언시스(QUIT) 3Q 를 11/10 에 냈는데 12/17 줄,
    한국전력(KEP) 3Q 6-K 를 12/15 에 냈는데 12/17 줄. 근거는 두 곳의 '실제 발표일'뿐이다 —
    Zacks 서프라이즈 이력(scrape_surprise.py, 분기별 실제 발표일 — StockNow 와 대조해 맞음)에서 5일 이상 앞이거나,
    외국 회사 분기 6-K 접수일(fpi_co.json)이 2일 이상 앞이면 뺀다(하루 차이는 시차라 둔다).
    실제 발표일을 모르면 건드리지 않는다 — 오늘 막 낸 회사의 줄을 지우면 안 된다."""
    rep = {}
    for f in sorted((HERE / "data").glob("surprise_us*.json")):
        try:
            for t, v in json.loads(f.read_text(encoding="utf-8")).get("stocks", {}).items():
                for x in v.get("s") or []:
                    if len(x) >= 2 and re.match(r"\d{4}-\d\d-\d\d$", str(x[1] or "")):
                        rep.setdefault(t, {})[x[0]] = (x[1], 5)
        except (OSError, ValueError):
            pass
    try:
        fpi = json.loads((HERE / "data" / "fpi_co.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        fpi = {}
    for k, v in fpi.items():
        for e, q in (v.get("q") or {}).items():
            m = re.search(r"_filed(\d{4}-\d\d-\d\d)", str((q or {}).get("src") or ""))
            if m and k.startswith("us:"):
                old = rep.setdefault(k[3:], {}).get(e[:7])
                if not old or m.group(1) < old[0]:
                    rep[k[3:]][e[:7]] = (m.group(1), 2)
    out, gone = [], []
    for r in rows:
        m = re.match(r"(\d{4})년 (\d{1,2})월", r[3] or "")
        hit = m and (rep.get(str(r[1])) or {}).get(f"{m.group(1)}-{int(m.group(2)):02d}")
        if hit and (date.fromisoformat(r[0]) - date.fromisoformat(hit[0])).days >= hit[1]:
            gone.append(f"{r[1]} {r[0]}(실제 {hit[0]})")
            continue
        out.append(r)
    if gone:
        print(f"  us: 이미 발표한 분기에 늦게 붙은 날짜 {len(gone):,}건 뺌 — 최근: {', '.join(gone[-5:])}")
    return out


_NQ_MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _nq_period(fy):
    """'2026년 9월 분기' -> 'Sep 2026'(나스닥 EPS 이력의 period 꼴). 못 읽으면 ''."""
    m = re.match(r"(\d{4})년 (\d{1,2})월", fy or "")
    return f"{_NQ_MON[int(m.group(2)) - 1]} {m.group(1)}" if m else ""


def write_seg_holes(screen=None, sop=None):
    """**다 채운 회사·분기는 다시 안 본다**(회원님 11/05: "이미 완성한 기업은 과거 데이터는 건들 필요 없으니 더 가벼워지는 거 아님?").
    1Q18 이후 총매출이 있는데 사업부가 빈 분기 종료일을 data/seg_holes.json 에 적는다. 옛 이력 수집기(일본·미국)가 이 목록에 있는
    회사의, 그 분기를 담은 공시만 받는다. 빈칸이 없는 회사는 아예 안 건드린다."""
    def cov(rec, e):
        ed = date.fromisoformat(e)
        for r in (rec or {}).get("pts") or []:
            if re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) and abs((date.fromisoformat(r[0]) - ed).days) <= 20 and any(v for v in r[1:]):
                return True
        return False
    out = {}
    # **화면 기준**(11/05): 원자료에 칸이 있어도 틀려서 화면 직전에 지워진 분기는 빈칸이다 — 원자료 기준으로 적었더니 AI 메우기가
    # 그 분기를 '있다'고 보고 영영 안 물었다.
    shown = {k: {r[0] for r in v.get("pts") or [] if any(x is not None for x in r[1:])} for k, v in (screen or {}).items()}
    for key, f in FIN.items():
        if f.get("freq") not in ("Q", "H") or key.startswith(("kr:", "eu:")):     # 한국은 수집기가 없다 — 다른 수집기가 kr: 열쇠를 두드리지 않게
            continue
        if screen is not None and key in shown:
            miss = [p["end"] for p in f.get("points") or []
                    if p.get("end") and p["end"] >= "2018-01-01" and p.get("rev") and p.get("label") not in shown[key]]
        else:
            miss = [p["end"] for p in f.get("points") or []
                    if p.get("end") and p["end"] >= "2018-01-01" and p.get("rev") and not cov(SEG.get(key), p["end"])]
        if miss:
            out[key] = sorted(set(miss))
    # **맨 끝 분기만 빈 일본 회사**(12/25): 2분기 단신에는 부문표를 안 싣고 11월 반기보고서에만 싣는 회사들이다. 수집기가 80일마다 시총
    # 차례로 다시 받아서, 보고서가 나오고도 몇 주 동안 비어 있었다(130곳). late 에 그 분기 끝날을 적어 맨 앞에서 받게 한다.
    late = {}
    for key, f in FIN.items():
        pts = [p for p in f.get("points") or [] if p.get("end") and p.get("rev")]
        if not key.startswith("jp:") or f.get("freq") != "Q" or not pts:
            continue
        for s in (screen or {}, sop or {}):
            have = {r[0] for r in (s.get(key) or {}).get("pts") or [] if any(x is not None for x in r[1:])}
            if have and pts[-1].get("label") not in have:
                late[key] = pts[-1]["end"]
    (HERE / "data" / "seg_holes.json").write_text(json.dumps({"ts": datetime.now(timezone.utc).isoformat()[:16], "holes": out, "late": late},
                                                             ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  빈 분기 목록: {len(out):,}곳 · {sum(map(len, out.values())):,}분기")


def seg_none(on_screen, seg):
    """**없는 숫자는 없다고 쓴다**(회원님 11/05: "전혀 없는 숫자는 없다고 쓰고"). 근거가 있는 것만 —
    일본 결산단신의 「単一セグメント…記載を省略」(scrape_seg_hist_jp 의 single) · AI 가 원문을 읽었는데 사업부·지역 표가
    아예 없던 공시(ai_fill 의 none). 키 -> {"s": 1(단일 사업부)} 또는 {"d": [원문을 본 공시 이름…]}."""
    out = {}
    for name in sorted(p.name for p in (HERE / "data").glob("segments_hist_jp_s*.json")):
        if True:
            try:
                j = json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for c, ends in (j.get("single") or {}).items():
                k = "jp:" + c
                if k in on_screen and ends:
                    out[k] = {"s": 1, "e": max(ends)}
    for i in range(4):
        try:
            j = json.loads((HERE / "data" / f"ai_fill_s{i}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for k, labs in (j.get("none") or {}).items():
            if k in on_screen and k not in out and labs:
                out[k] = {"d": sorted(set(labs))[-6:]}
    # 단일 사업부라 적혀 있는데 사업부 그림이 있으면(옛날엔 나눴던 회사) 그림이 이긴다 — 그때는 적지 않는다
    return {k: v for k, v in out.items() if not (v.get("s") and k in seg)}


def mon_none(nums):
    """회사마다 **월차 공시가 실제로 없던 달**(최근 2년, 값 없는 칸만) — scrape_mon_hist 가 yanoshin 목록 전체에서 읽은 '낸 달'
    (data/monthly_hist_jp.json 의 periods)에 없는 달. 목록을 못 본 회사(IR 전용)는 비워 둔다 — 확인 못 한 것을 없다고 쓰지 않는다."""
    try:
        per = json.loads((HERE / "data" / "monthly_hist_jp.json").read_text(encoding="utf-8")).get("periods") or {}
    except (OSError, ValueError):
        return {}
    today = date.today()
    win = []
    y, m = today.year, today.month
    for _ in range(25):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        win.append(f"{y:04d}-{m:02d}")
    out = {}
    for c, v in nums.items():
        ps = set(per.get(c) or [])
        if c not in per or not ps:
            continue
        have = {r[0] for r in v.get("m") or [] if r[1] is not None or r[2] is not None}
        first = min(ps)
        miss = [p for p in win if p not in have and p not in ps and p >= first and p < max(ps)]
        if miss:
            out[c] = sorted(miss)
    return out

def load_surprise(keys):
    """Zacks EPS 서프라이즈 이력(scrape_surprise.py) -> {us:티커: [[회계분기 'YYYY-MM', %], ...]} — 2017-10 이후 최대 36칸."""
    st = {}
    for f in sorted((HERE / "data").glob("surprise_us*.json")):         # 갈래마다 제 파일(surprise_us_s0.json …)
        try:
            for t, v in json.loads(f.read_text(encoding="utf-8")).get("stocks", {}).items():
                if v.get("s") and len(v["s"]) >= len((st.get(t) or {}).get("s") or []):
                    st[t] = v
        except (OSError, ValueError):
            pass
    return {"us:" + t: [[x[0], x[2]] for x in v["s"] if x[0] >= "2017-10"][-36:]
            for t, v in st.items() if v.get("s") and "us:" + t in keys}


def load_holders(on_screen):
    """주요 주주 표(회원님 12/13 — docs/intent/shareholders.md). 일본 有報 大株主·미국 DEF 14A 에서
    손으로 뜬 data/holders.json 을 화면에 실린 종목 것만 싣는다. 없는 회사는 표를 안 띄운다."""
    try:
        co = json.load(open(HERE / "data" / "holders.json", encoding="utf-8")).get("co", {})
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in co.items() if k in on_screen and v.get("rows")}


def _desc_ai():
    """AI 가 원문에서 옮긴 사업 설명 한 줄(ai_desc.py → data/desc_ko_ai.json, 회원님 11/03)."""
    out = {}
    for f in sorted((HERE / "data").glob("desc_ko_ai*.json")):         # 갈래마다 제 파일(desc_ko_ai_s0.json …)
        try:
            out.update(json.loads(f.read_text(encoding="utf-8")).get("ko", {}))
        except (OSError, ValueError):
            pass
    return out


def load_desc():
    """받아둔 사업 설명 원문. 한국어가 없는 종목에만 쓴다.

    회사 설명이 아닌 것이 담겨 있으면 여기서 거른다 — stockanalysis SEO 껍데기
    ("Company profile for …"), 닛케이 페이지 소개문(【日本経済新聞】…), HTML
    속성 부스러기('…">')가 실제로 담겼었다. 수집기(scrape_desc.py 의 junk())가
    다시 받을 때까지는 빈칸이 낫다 — 페이지 광고문을 회사 설명이라고 싣는 것보다.
    """
    p = HERE / "data" / "desc.json"
    if not p.exists():
        return {}
    try:
        stocks = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError) as e:
        print(f"  ! desc.json 읽기 실패: {e}")
        return {}
    out, dropped = {}, 0
    for k, v in stocks.items():
        t = v.get("t") or ""
        if (t.startswith("Company profile for") or "日本経済新聞" in t
                or '">' in t[:120]):
            dropped += 1
            continue
        out[k] = dict(v, t=unescape(t))                       # 'M&amp;A' 가 그대로 보이던 50곳(12/24)
    if dropped:
        print(f"  사업 설명 원문 중 껍데기 {dropped}건은 싣지 않는다")
    return out


REVFIX = [0]


def seg_repair():
    """**분기마다 '합이 총매출과 맞는 조합'을 골라 쓴다(11/10).** 숫자는 받아 놓고도 화면이 비던 까닭이 이것이었다 —
      · AMD 2Q21: 나중 공시의 재표시 비교치(새 부문 둘만 — 합이 매출의 22%)가 그 칸을 차지해, 제대로 된 옛 기준 줄(합 = 매출)이 못 들어갔다
      · 맥도날드 2018: 옛 기준 넷 + 재표시 새 기준 둘이 한 칸에 섞여 합이 1.7배 → '튄 칸'으로 통째로 빠졌다
      · 코노코필립스 4분기: 연간 − 9개월이 일부 부문만 되살아나 반쪽
    회원님: "채팅에서 물으면 빈칸 없이 다 알려주면서 이건 왜 못 하냐" — 채팅의 나는 공시 표를 놓고 합이 맞는 줄을 고른다. 그 규칙을 그대로 옮긴다.
    후보 = 지금 칸 + 옛 분기 이력(segments_hist_* 의 stocks·more)의 같은 분기 줄. 줄 전체가 맞으면 그것, 아니면 그 줄의 이름 부분집합(10개 이하) 중
    합이 그 회사 평소 비율(대개 1.0)×총매출의 1.5% 안인 것. 앞 분기에서 쓴 이름과 많이 겹치는 쪽(같은 기준이 이어지게) → 이름이 많은 쪽 차례로 고른다.
    지금 칸이 멀쩡하면(평소 비율 ±5%) 손대지 않는다. 평소 비율을 못 잡는 회사(멀쩡한 칸 6개 미만)는 건드리지 않는다."""
    from itertools import combinations
    hist = {}
    sa_all = _read_stocks("financials_intl.json").get("stocks") or {}
    for name in sorted(p.name for p in (HERE / "data").glob("segments_hist_*_s*.json")):
        hj = _read_stocks(name)
        for k0, v in list((hj.get("stocks") or {}).items()) + [(k0, v) for k0, lst in (hj.get("more") or {}).items() for v in lst]:
            hist.setdefault(k0 if ":" in k0 else "us:" + k0, []).append(v)
    for k0, lst in SEG_CAND.items():
        hist.setdefault(k0, []).extend(lst)
    for k0, v in AI_SEG_REC.items():
        hist.setdefault(k0, []).append(v)
    fixed = cos = 0
    odd_rows = []
    for k, f in FIN.items():
        base = SEG.get(k)
        if not base or f.get("freq") not in ("Q", "H"):
            continue
        bpts = [r for r in base.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))]
        if len(bpts) != len(base.get("pts") or []) or len(bpts) < 6:
            continue
        fin = [(date.fromisoformat(p["end"]), p["end"], p["rev"]) for p in f.get("points") or [] if p.get("end") and p.get("rev")]
        pobj = {p["end"]: p for p in f.get("points") or [] if p.get("end")}

        def rev_at(e):
            d = date.fromisoformat(e)
            c = min(fin, key=lambda x: abs((x[0] - d).days), default=None)
            return c if c and abs((c[0] - d).days) <= 20 else None
        names = list(base["names"])
        rat = []
        for r in bpts:
            c = rev_at(r[0])
            sm = sum(v for v in r[1:] if v)
            if c and sm:
                rat.append(sm / c[2])
        good = sorted(x for x in rat if 0.9 <= x <= 1.7)
        if len(good) < 6:
            continue
        m = good[len(good) // 2]
        if sum(1 for x in good if abs(x / m - 1) <= 0.05) < 0.6 * len(good):
            continue                                   # 비율이 고르지 않은 회사 — 맞춰 볼 잣대가 없다
        rows = {r[0]: r for r in bpts}

        def row_near(e):
            d = date.fromisoformat(e)
            return next((r for r in bpts if abs((date.fromisoformat(r[0]) - d).days) <= 20), None)
        def cand_rows(_d, cur_d):
            cands = [cur_d] if cur_d else []
            # **결산 분기 되살리기**: 누계 줄(연간·9개월)이 있으면 '연간 − 9개월', 없으면 '연간 − 지금 화면의 앞 세 분기'를 줄 단위로.
            # 이름은 열쇠(seg_key)로 맞추고, 아래 합 검산을 통과해야 쓴다.
            for h in hist.get(k, []):
                for _ax, rows_c in (h.get("cum") or {}).items():
                    for ck, arow in rows_c.items():
                        ce, _, cq = ck.partition("|")
                        if cq != "4" or abs((date.fromisoformat(ce) - _d).days) > 20:
                            continue
                        ak = {seg_key(n): (n, v) for n, v in arow.items()}
                        for ck2, yrow in rows_c.items():          # 연간 − 9개월
                            e2, _, q2 = ck2.partition("|")
                            if q2 == "3" and 70 <= (_d - date.fromisoformat(e2)).days <= 115:
                                yk = {seg_key(n): v for n, v in yrow.items()}
                                if set(ak) <= set(yk):
                                    cands.append({n: v - yk[kk] for kk, (n, v) in ak.items() if v - yk[kk] > 0})
                        q3 = []                                      # 연간 − 앞 세 분기(화면 값)
                        for back in (91, 182, 273):
                            pr = next((r for r in bpts if abs((_d - date.fromisoformat(r[0])).days - back) <= 20), None)
                            if pr:
                                q3.append({seg_key(names[i]): v for i, v in enumerate(pr[1:]) if v})
                        if len(q3) == 3 and all(set(ak) <= set(q) for q in q3):
                            cands.append({n: v - sum(q[kk] for q in q3) for kk, (n, v) in ak.items() if v - sum(q[kk] for q in q3) > 0})
            for h in hist.get(k, []):
                # **지역 축 줄은 사업부 칸의 후보가 아니다**(힘스 12/14 — 합이 맞는다고 3Q26 칸에 '미국·비미국'이 앉았다).
                # (목록을 미리 걸러 두면 아래 '결산 분기 총매출 고치기'가 hist 에 더하는 줄을 못 본다 — 여기서 거른다)
                if _is_geo(h) != _is_geo(base):
                    continue
                for r in h.get("pts") or []:
                    if re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) and abs((date.fromisoformat(r[0]) - _d).days) <= 20:
                        cands.append({n: v for n, v in zip(h.get("names") or [], r[1:]) if v})
            return cands

        prev_names, changed = set(), 0
        recent, revfix = [], 0
        # q 프레임은 SEC 자료에만 있다 — 일본·홍콩·stockanalysis 점에는 아예 없어 전부 '되살린 분기'로 보였다(시험 빌드에서 일본 빈칸이 늘었다)
        us_q = k.startswith("us:") and sum(1 for p in f.get("points") or [] if p.get("q")) >= 6
        sa_pts = [p for p in (sa_all.get(k) or {}).get("points") or [] if p.get("end") and p.get("rev")] if us_q else []
        for _d, e, rev in sorted(fin):
            if e < "2017-01-01":
                continue
            cur = row_near(e)
            cur_d = {names[i]: v for i, v in enumerate(cur[1:]) if v} if cur else {}
            # **결산 분기 총매출이 틀린 회사**(11/10): 10-K 에는 연간만 있어 4분기 총매출을 '연간 − 9개월'로 만드는데, 두 값의 매출 항목이
            # 다르면 엉뚱한 값이 된다(코노코필립스 4Q21 38.8억 — 실제 약 150억 · 엑셀론 −82억 · AIG −148억). 그러면 사업부 합 검산도
            # 영영 못 통과해 4분기 사업부가 비었다. 앞 세 분기 가운뎃값의 0.6배 밑·1.7배 위(또는 음수)인 **되살린** 4분기(q 프레임 없음)에
            # 한해, 앞 분기와 **부문 이름이 똑같은** 줄이 있으면 그 합 ÷ 평소 비율을 4분기 총매출로 쓴다(매출·사업부 두 그림을 같이 고친다).
            po = pobj.get(e)
            med3 = sorted(recent[-3:])[1] if len(recent) >= 3 else None
            # 따로 온 stockanalysis 값과 3% 안에서 같으면 맞는 총매출이다 — 건드리지 않는다(제리스 4Q21: 회사 인수로 11 → 21.4백만 달러가 됐는데
            # 사들인 약이 빠진 옛 사업부 줄에 맞춰 11.1 로 되돌려 놓았다, 12/24).
            same = any(abs((date.fromisoformat(p["end"]) - _d).days) <= 10 and abs(rev / p["rev"] - 1) <= 0.03 for p in sa_pts)
            # **총매출이 0 이하일 때만 고친다**(12/24). 이 규칙은 '연간 − 9개월'이 항목을 섞어 터무니없던 때 만든 것이다. 재무 수집기가 누계끼리 빼게 고친 뒤로는
            # 맞는 총매출을 부문 합 ÷ 평소 비율로 덮고 있었다 — 54분기 가운데 맞게 고친 것이 셋뿐(보그워너 4Q20 3,926 → 3,281 은 델파이를 사들인 분기,
            # 앳모스 4분기 445 → 545 는 내부거래 몫이 철마다 다르다, 앱셀레라 4Q20 208 → 9.6 은 항체 로열티, 브리스토 2Q19 333 → 56 은 합병). 셋(윈덤 둘·애드밴스드 헬스)은
            # fix_cells.json 과 '0 이하' 조건이 맡는다.
            if us_q and po is not None and not po.get("q") and med3 and prev_names and not same and rev <= 0:
                pk = {seg_key(n) for n in prev_names}
                fixrow = None
                for c in cand_rows(_d, cur_d):
                    c = {n: v for n, v in c.items() if v and v > 0}
                    if len(c) >= 2 and {seg_key(n) for n in c} == pk and 0.5 <= sum(c.values()) / m / med3 <= 2.2:
                        fixrow = c
                        break
                if fixrow:
                    if len(REVFIX) < 14:
                        REVFIX.append(f"{k} {e} {rev / 1e9:.2f}→{sum(fixrow.values()) / m / 1e9:.2f}B")
                    po["rev"] = rev = sum(fixrow.values()) / m
                    po["revfix"] = 1
                    revfix += 1
                    cur_d = {}                      # 아래에서 이 줄을 후보로 다시 고르게(이름 맞추기·열 넣기)
                    if cur is not None:
                        for i in range(1, len(cur)):
                            cur[i] = None
                    hist.setdefault(k, []).append({"names": list(fixrow), "pts": [[e] + list(fixrow.values())]})
            recent.append(rev)
            if cur_d and abs(sum(cur_d.values()) / rev / m - 1) <= 0.05:
                prev_names = set(cur_d)
                continue
            cands = cand_rows(_d, cur_d)
            best = None
            for c in cands:
                items = [(n, v) for n, v in c.items() if v and v > 0]
                opts = []
                if len(items) >= 2 and abs(sum(v for _n, v in items) / rev / m - 1) <= 0.015:
                    opts.append(dict(items))
                elif 3 <= len(items) <= 10:
                    for size in range(len(items) - 1, 1, -1):
                        for sub in combinations(items, size):
                            if abs(sum(v for _n, v in sub) / rev / m - 1) <= 0.015:
                                opts.append(dict(sub))
                for o in opts:
                    key_ = (len({seg_key(n) for n in o} & {seg_key(n) for n in prev_names}), len(o))
                    if best is None or key_ > best[0]:
                        best = (key_, o)
            # **가운데 끼인 한 분기만 딴 축이면 앉히지 않는다**(12/24) — 같은 서류의 제품 축 '연간 − 9개월'은 합이 늘 맞아서
            # IBM 4Q19 · 이튼 3Q25 · 일루미나 4Q18 의 사업부 칸에 제품 줄이 앉았다. 앞뒤 분기끼리는 이름이 절반 넘게 같은데 이 줄만 다를 때다.
            # 앞뒤끼리도 다르거나(기준이 바뀐 자리) 마지막 분기면 그대로 둔다 — 다 막아 보니 회사가 나눔을 바꾼 뒤의 멀쩡한 분기 850개가 비었다.
            if best and prev_names and k.startswith("us:"):
                nx_ = next((r for r in bpts if r[0] > e and (date.fromisoformat(r[0]) - _d).days > 20 and sum(1 for v in r[1:] if v) >= 2), None)
                ks_, pk_ = ({seg_key(seg_ko(n)) for n in ns} for ns in (best[1], prev_names))      # 영문 이름만 다른 같은 부문(나이키 'NIKE Brand Total')이 있어 옮긴 이름으로 본다
                nk_ = {seg_key(seg_ko(names[i])) for i, v in enumerate(nx_[1:]) if v} if nx_ else set()
                beside = lambda a, b: 2 * len(a & b) >= min(len(a), len(b))                       # noqa: E731
                if nk_ and beside(pk_, nk_) and not beside(ks_, pk_) and not beside(ks_, nk_):
                    odd_rows.append(f"{k} {e}")
                    best = None
            if not best:
                if cur_d:
                    prev_names = prev_names or set(cur_d)
                continue
            pick = best[1]
            # 이름을 뼈대 이름에 맞춘다(같은 열쇠면 그 줄)
            for n in list(pick):
                hit = n if n in names else next((bn for bn in names if seg_key(bn) == seg_key(n)), None) or \
                    next((bn for bn in names if bn not in pick and seg_ko(bn) == seg_ko(n)), None)
                if hit and hit != n and hit not in pick:
                    pick[hit] = pick.pop(n)
            for n in pick:
                if n not in names:
                    names.append(n)
                    for r in bpts:
                        r.append(None)
            if cur is None:
                cur = [e] + [None] * len(names)
                bpts.append(cur)
            for i, n in enumerate(names):
                while len(cur) < len(names) + 1:
                    cur.append(None)
                cur[i + 1] = pick.get(n)
            prev_names = set(pick)
            changed += 1
        REVFIX[0] += revfix
        if changed:
            bpts.sort(key=lambda r: r[0])
            base["names"], base["pts"] = names, bpts
            fixed += changed
            cos += 1
    if fixed:
        print(f"  사업부 칸 바로잡기(합이 총매출과 맞는 조합으로): {fixed:,}칸 · {cos:,}곳 · 틀린 결산 분기 총매출을 고친 칸 {REVFIX[0]:,}")
        if len(REVFIX) > 1:
            print("    총매출 고친 예: " + " / ".join(REVFIX[1:]))
    if odd_rows:
        print(f"    합은 맞지만 앞뒤 분기와 이름이 딴판이라 안 앉힌 줄 {len(odd_rows):,} — " + " · ".join(odd_rows[:14]))


load_ai_fill()                 # 부문 이름 옮기기(seg_ko)가 정의된 뒤에 — 같은 지역의 두 표기(TW·Taiwan)를 한 줄로


def load_fpi_seg():
    """외국 기업 보도자료에서 읽은 사업부(FPI_SEG)를 SEG 에 — **헌 기록에 없는 분기만** 줄째 더한다(있는 분기는 안 건드린다).
    이름은 열쇠(seg_key)가 같으면 같은 줄, 아니면 새 줄이다(회사가 표기를 바꾼 옛 기준 — 그림이 가른다).
    처음에는 `_ai_fill_one` 에 맡겼는데 이름이 안 겹치는 옛 분기를 통째로 흘렸다(11/10 알리바바 2018~21 열세 분기 · 핀둬둬 1Q18~2Q19)."""
    n = 0
    for k, segs in FPI_SEG.items():
        old = SEG.get(k)
        if not old:
            rec = _as_rec(segs, "사업부")
            if rec:
                rec.pop("axis", None)
                rec["fpiq"] = 1                              # 전 줄이 보도자료 석 달 칸(pack_seg 가 반기로 오해하지 않게)
                SEG[k] = rec
                n += len(rec["pts"])
            continue
        pts = [list(r) for r in old.get("pts") or []]
        if not all(re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) for r in pts):
            continue
        names = list(old["names"])
        have = [date.fromisoformat(r[0]) for r in pts if any(v for v in r[1:])]
        add = 0
        for e in sorted(segs):
            d = date.fromisoformat(e)
            if any(abs((h - d).days) <= 20 for h in have):
                # **그 자리에 헌 줄이 있어도, 어긋난 줄이면 갈아 끼운다**(11/11 — 화면이 버리는 줄이라 빈칸으로 보이던 자리 29칸).
                # 새 값은 '합 ÷ 그 분기 총매출'이 검산을 통과한 칸이다. 헌 줄의 합이 새 값의 합과 5% 넘게 다를 때만(같으면 안 건드린다).
                rv = (FPI_FILL.get(k) or {}).get(e)
                oldrow = next((r for r in pts if abs((date.fromisoformat(r[0]) - d).days) <= 20 and any(v for v in r[1:])), None)
                tot_new = sum(v for v in segs[e].values() if v)
                tot_old = sum(v for v in oldrow[1:] if v) if oldrow else 0
                if not rv or not oldrow or not tot_new or abs(tot_old / tot_new - 1) <= 0.05:
                    continue
                pts = [r for r in pts if r is not oldrow]
            row = {}
            for nm, v in segs[e].items():
                # **이름이 글자 그대로 같으면 같은 줄**(11/12 삿포로 2501): seg_key 는 일본어를 통째로 지워 빈 글자가 되므로 일본 이름은 늘 '새 줄'로
                # 붙었고, 같은 이름의 줄이 여럿 생겨 그 줄마다 같은 값이 들어가 합이 3~4배가 됐다. 글자가 같으면 먼저 그 줄을 쓴다.
                hit = next((bn for bn in names if bn == nm), None) or \
                    next((bn for bn in names if seg_key(bn) and seg_key(bn) == seg_key(nm)), None)
                if hit is None:
                    names.append(nm)
                    hit = nm
                row[hit] = v
            pts = [r for r in pts if abs((date.fromisoformat(r[0]) - d).days) > 20]     # 값 없는 빈 줄이 그 자리에 있으면 갈아 끼운다
            pts.append([e] + [row.get(x) for x in names])
            add += 1
        if add:
            for r in pts:
                while len(r) < len(names) + 1:
                    r.append(None)
            pts.sort(key=lambda r: r[0])
            SEG[k] = dict(old, names=names, pts=pts)
            n += add
    if n:
        print(f"  외국 기업 6-K 보도자료 사업부: {n:,}칸 · {len(FPI_SEG):,}곳")


try:
    load_fpi_seg()
except Exception as _e:                      # noqa: BLE001
    print(f"  ! 외국 기업 사업부 싣기 실패: {_e!r}")


def _seg_ratio(rec, fin_pts):
    """부문 기록 하나의 '부문 합 ÷ 총매출' 평소값 — 고른 회사만(0.9~1.7 칸이 6개 이상, 그중 60% 가 가운뎃값 ±5%). 못 잡으면 None."""
    rat = []
    for r in rec.get("pts") or []:
        if not re.match(r"\d{4}-\d\d-\d\d$", str(r[0])):
            continue
        d = date.fromisoformat(r[0])
        c = min(fin_pts, key=lambda x: abs((x[0] - d).days), default=None)
        sm = sum(v for v in r[1:] if v)
        if c and abs((c[0] - d).days) <= 20 and c[1] and sm:
            rat.append(sm / c[1])
    good = sorted(x for x in rat if 0.9 <= x <= 1.7)
    if len(good) < 6:
        return None
    m = good[len(good) // 2]
    return m if sum(1 for x in good if abs(x / m - 1) <= 0.05) >= 0.6 * len(good) else None


Q4FIX = {"rev": 0, "cos": set(), "ex": [], "jp": 0, "jpcos": set(), "jpex": []}


def fin_rev_by_seg():
    """**SEC 총매출이 틀린 분기를 stockanalysis 값으로 바꾼다 — 사업부 합이 그쪽을 가리킬 때만**(12/11 회원님: "4분기 빠진 회사가 너무 많다").
    리바이스 4Q23: SEC 총매출 1,305(10-K 연간 재표시값 − 옛 9개월 — 도커스 매각으로 연간만 계속사업 기준이 됐다) · stockanalysis 1,642 ·
    사업부 합(이력의 같은 분기) 1,642. 틀린 총매출과 대 보다 사업부 칸이 '합이 평소와 12% 넘게 어긋난 칸'으로 지워져 4분기만 비었다.
    바꾸는 조건: stockanalysis 와 3% 넘게 다르고, 같은 분기 부문 줄(SEG·GEO·옛 이력) 하나가 '평소 비율 × stockanalysis' 의 2% 안이며
    '평소 비율 × SEC' 와는 5% 넘게 어긋날 때. 두 소스 + 사업부 합이 한쪽을 가리키는 셈이라 지어낸 값이 아니다.
    정의가 늘 다른 회사(셰브런 — 소비세 포함)는 평소 비율이 SEC 기준으로 잡혀 이 조건에 안 걸린다."""
    from scrape_fin_intl import stocks_of
    try:
        intl = stocks_of(HERE / "data" / "financials_intl.json")
    except (ValueError, OSError):
        intl = {}
    hist = {}
    for name in sorted(p.name for p in (HERE / "data").glob("segments_hist_us_s*.json")):
        for k0, v in (_read_stocks(name).get("stocks") or {}).items():
            hist.setdefault(k0 if ":" in k0 else "us:" + k0, []).append(v)
    for k, f in FIN.items():
        if not k.startswith("us:") or f.get("freq") != "Q" or (f.get("cur") or "USD") != "USD":
            continue
        if k in ("us:VISN", "us:FWDI", "us:GFF"):    # 사업부 줄 자체가 엉망 — 총매출만 바꾸면 합이 1.2~1.6배인 칸이 검사를 통과해 새로 뜬다(12/11)
            continue
        w = intl.get(k) or {}
        if (w.get("cur") or "USD") != "USD" or w.get("freq") not in (None, "Q"):
            continue
        wi = [(date.fromisoformat(p["end"]), p["rev"]) for p in w.get("points") or [] if p.get("end") and p.get("rev")]
        if len(wi) < 4:
            continue
        fin_pts = [(date.fromisoformat(p["end"]), p.get("rev")) for p in f.get("points") or [] if p.get("end")]
        recs = []
        for src in (SEG.get(k), GEO.get(k)):
            if src:
                m = _seg_ratio(src, fin_pts)
                if m:
                    recs.append((m, [src] + (hist.get(k, []) if src is SEG.get(k) else [])))
        if not recs:
            continue
        for p in f.get("points") or []:
            rv, e = p.get("rev"), p.get("end")
            if not (rv and e):
                continue
            d = date.fromisoformat(e)
            iv = next((x[1] for x in wi if abs((x[0] - d).days) <= 10), None)
            if not iv or iv <= 0 or abs(rv / iv - 1) <= 0.03:
                continue
            # 부문 줄 하나라도 SEC 값과 맞으면 SEC 가 맞다 — 다시 쓴 기준이 이 분기부터 시작했는데 옛 이력의 옛 부문 합이 옛 매출을 가리킨 것이다
            # (인터내셔널페이퍼 1Q24: 다시 쓴 3,915 와 새 부문 3,834 가 있는데 옛 부문 합을 보고 4,619 로 되돌렸다. 12/24)
            if any(re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) and abs((date.fromisoformat(r[0]) - d).days) <= 20
                   and abs(sum(v for v in r[1:] if v and v > 0) / (m * rv) - 1) <= 0.02
                   for m, srcs in recs for s in srcs for r in s.get("pts") or [] if m * rv > 0):
                continue
            hit = False
            for m, srcs in recs:
                for s in srcs:
                    for r in s.get("pts") or []:
                        if not re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) or abs((date.fromisoformat(r[0]) - d).days) > 20:
                            continue
                        sm = sum(v for v in r[1:] if v and v > 0)
                        if sm and abs(sm / (m * iv) - 1) <= 0.02 and abs(sm / (m * rv) - 1) > 0.05:
                            hit = True
                            break
                    if hit:
                        break
                if hit:
                    break
            if hit:
                # **바꾼 값이 앞뒤 흐름에 맞아야 한다**(12/11): 정의가 다른 소스로 몇 칸만 갈아끼우면 실적 막대가 들쭉날쭉해진다
                # (레이먼드제임스 4Q23: SEC 3,520 은 앞뒤 3,515·3,638 과 이어지는데 stockanalysis 3,034 는 순매출 기준이라 튄다).
                # 기준 = SEC 앞뒤 분기 평균과 1년 전 같은 분기. 새 값이 둘 다에 옛 값보다 가깝고, 앞뒤 평균의 ±20% 안일 때만 바꾼다.
                srt = sorted((date.fromisoformat(q["end"]), q.get("rev0", q.get("rev"))) for q in f.get("points") or [] if q.get("end") and q.get("rev"))
                ix = next((i for i, x in enumerate(srt) if x[0] == d), None)
                nb = [srt[i][1] for i in (ix - 1, ix + 1) if ix is not None and 0 <= i < len(srt) and abs((srt[i][0] - d).days) < 120 and srt[i][1] > 0]
                ya = next((x[1] for x in srt if 330 <= (d - x[0]).days <= 400 and x[1] > 0), None)
                refs = ([sum(nb) / len(nb)] if nb else []) + ([ya] if ya else [])
                if not nb or not all(abs(iv / r - 1) < abs(rv / r - 1) for r in refs) or abs(iv / refs[0] - 1) > 0.20:
                    continue
                if len(Q4FIX["ex"]) < 60:
                    Q4FIX["ex"].append(f"{k} {e} {rv / 1e6:,.0f}→{iv / 1e6:,.0f}M")
                p["rev0"] = rv                     # 바꾸기 전 값 — 뒷단속이 '원래 보이던 칸'을 가린다
                p["rev"] = iv
                p["revfix"] = 1
                Q4FIX["rev"] += 1
                Q4FIX["cos"].add(k)
    if Q4FIX["rev"]:
        print(f"  SEC 총매출을 stockanalysis 값으로 바꾼 분기(사업부 합이 그쪽과 맞음): {Q4FIX['rev']:,}칸 · {len(Q4FIX['cos']):,}곳")
        print("    예: " + " / ".join(Q4FIX["ex"]))


def _jp_norm(n):
    n = re.sub(r"[\s　「」『』()（）・㈱]", "", str(n))
    n = re.sub(r"(事業|部門|セグメント|関連事業)$", "", n)
    return n.lower()


def jp_q4_from_annual():
    """**일본 결산 분기 = 有報 연간 − 앞 세 분기**(12/11 회원님: "4분기 빠진 회사가 너무 많다"). 결산단신 첨부에 연간 부문 표가 없는
    회사가 많아 결산 분기(3월 결산이면 1Q 칸)만 비었다. edinetdb 연간 부문(segments_jp_hist 의 rows)은 2014년치부터 있다.
    지어 넣지 않게 거는 조건(하나라도 어긋나면 그 칸은 비운다):
      · 그 해 연간 합이 우리 총매출 네 분기 합(× 평소 비율)과 3% 안 — 그래야 그 칸이 그 해의 결산 분기다
      · 앞 세 분기 줄이 다 있고, 거기 값이 있는 부문이 전부 연간 줄과 짝지어진다(이름이 같거나, 아니면 '연간 ÷ 세 분기 합'이
        1.15~1.8 인 연간 줄이 딱 하나)
      · 되살린 값이 전부 양수이고 그 부문 세 분기 평균의 0.3~3배
      · 되살린 칸의 합이 그 분기 총매출 × 평소 비율과 3% 안"""
    ann_all = _read_stocks("segments_jp_hist.json").get("stocks") or {}
    for k, rec in SEG.items():
        if not k.startswith("jp:"):
            continue
        a, f = ann_all.get(k), FIN.get(k)
        if not a or not a.get("rows") or not f or f.get("freq") != "Q":
            continue
        pts = [r for r in rec.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))]
        if len(pts) != len(rec.get("pts") or []) or len(pts) < 4:
            continue
        names = list(rec.get("names") or [])
        fin = sorted((date.fromisoformat(p["end"]), p["rev"]) for p in f.get("points") or [] if p.get("end") and p.get("rev"))
        m = _seg_ratio(rec, fin)
        if not m or not 0.95 <= m <= 1.3:
            continue
        byyear = {}
        for r in a["rows"]:
            if len(r) >= 3 and r[2] is not None:
                byyear.setdefault(r[0], {})[r[1]] = r[2]
        rowd = [(date.fromisoformat(r[0]), r) for r in pts]

        def near(lst, d):
            return next((x for x in lst if abs((x[0] - d).days) <= 20), None)
        add = []
        for i, (d4, rv4) in enumerate(fin):
            if i < 3 or near(rowd, d4) or d4 < date(2017, 1, 1):
                continue
            q123 = fin[i - 3:i]
            if (d4 - q123[0][0]).days > 300:
                continue
            tot4 = rv4 + sum(x[1] for x in q123)
            yr = next((y for y in (d4.year, d4.year - 1, d4.year + 1)
                       if sum(v for v in byyear.get(y, {}).values() if v and v > 0)
                       and abs(sum(v for v in byyear[y].values() if v and v > 0) / (tot4 * m) - 1) <= 0.03), None)
            if yr is None:
                continue
            rows3 = [near(rowd, x[0]) for x in q123]
            if any(r is None for r in rows3):
                continue
            live = [j for j in range(len(names)) if all(j + 1 < len(r[1]) and r[1][j + 1] for r in rows3)]
            # 세 분기 중 어디든 값이 있는 부문이 live 밖에 있으면(한두 분기만 있는 부문) 칸이 반쪽이 된다 — 안 한다
            if len(live) < 2 or any(j + 1 < len(r[1]) and r[1][j + 1] and j not in live for r in rows3 for j in range(len(names))):
                continue
            ay = byyear[yr]
            amap = {}
            for j in live:
                nm = names[j]
                hit = [an for an in ay if an == nm] or \
                    [an for an in ay if _jp_norm(nm) and _jp_norm(an) == _jp_norm(nm)] or \
                    [an for an in ay if seg_key(an) and seg_key(an) == seg_key(nm)]
                if len(hit) == 1:
                    amap[j] = hit[0]
            # 이름이 안 맞는 부문은 값으로 — '연간 ÷ 세 분기 합'이 1.15~1.8 인 남은 연간 줄이 딱 하나이고, 그 줄도 이 부문 하나에만 맞을 때
            left_a = [an for an in ay if an not in amap.values() and ay[an] and ay[an] > 0]
            left_j = [j for j in live if j not in amap]
            fits = {j: [an for an in left_a if 1.15 <= ay[an] / sum(r[1][j + 1] for r in rows3) <= 1.8] for j in left_j}
            for j in left_j:
                if len(fits[j]) == 1 and sum(1 for jj in left_j if fits[j][0] in fits[jj]) == 1:
                    amap[j] = fits[j][0]
            if len(amap) != len(live) or len(set(amap.values())) != len(amap):
                continue
            new = {}
            for j, an in amap.items():
                q3 = sum(r[1][j + 1] for r in rows3)
                v = ay[an] - q3
                if v <= 0 or not 0.3 <= v / (q3 / 3) <= 3:
                    new = None
                    break
                new[j] = v
            if not new or abs(sum(new.values()) / (rv4 * m) - 1) > 0.03:
                continue
            row = [d4.isoformat()] + [new.get(j) for j in range(len(names))]
            add.append(row)
            if len(Q4FIX["jpex"]) < 8:
                Q4FIX["jpex"].append(f"{k} {row[0]}")
        if add:
            rec["pts"] = sorted([list(r) for r in rec["pts"]] + add, key=lambda r: str(r[0]))
            Q4FIX["jp"] += len(add)
            Q4FIX["jpcos"].add(k)
    if Q4FIX["jp"]:
        print(f"  일본 결산 분기를 '有報 연간 − 앞 세 분기'로 채운 칸: {Q4FIX['jp']:,}칸 · {len(Q4FIX['jpcos']):,}곳 (예: {' / '.join(Q4FIX['jpex'])})")


try:
    fin_rev_by_seg()
except Exception as _e:                      # noqa: BLE001
    print(f"  ! SEC 총매출 바로잡기 실패: {_e!r}")
try:
    jp_q4_from_annual()
except Exception as _e:                      # noqa: BLE001
    print(f"  ! 일본 결산 분기 되살리기 실패: {_e!r}")
try:
    seg_repair()
except Exception as _e:                      # noqa: BLE001 — 바로잡기가 죽어도 빌드는 간다
    print(f"  ! 사업부 칸 바로잡기 실패: {_e!r}")


def seg_fy_fix():
    """**결산 분기(4분기)를 '연간 − 9개월 누계'로 다시 만든다 — 검산은 그 해 9개월치의 비율로**(11/10 회원님: "4분기만 비는 오류가 미국에 유독 많다").

    원자료(segments_hist_us_* 의 cum — 연간·9개월 누계 줄)는 이미 있었다. 캐터필러 4Q22: 연간 − 9개월 = 건설 68.5 · 자원 34.4 ·
    **에너지·운송 68.2억**(회사 발표 그대로)인데 화면 칸에는 100.8억이 앉아 합이 안 맞았고 `seg_unannual` 이 그 칸을 통째로 뺐다.
    `seg_repair` 도 같은 뺄셈을 후보로 만들지만 **'평소 비율'이 고른 회사만** 본다 — 캐터필러는 상계 전 총액 줄이 섞여 비율이 두 갈래
    (1.02·1.10)라 통째로 건너뛰었다. 여기서는 평소 비율 대신 **같은 해 9개월치의 '부문 합 ÷ 총매출'**과 견준다(2% 안) — 같은 표의
    같은 줄들이라 해마다 기준이 달라도 맞는다. 소계 줄(다른 줄들의 합과 원 단위까지 같은 줄)은 뺀다. 지금 칸이 이미 그 비율이면 안 건드린다.
    총매출 쪽이 틀린 4분기는 비율이 안 맞아 저절로 빠진다(지어 넣지 않는다)."""
    fixed = cos = 0
    for name in sorted(p.name for p in (HERE / "data").glob("segments_hist_us_s*.json")):
        for k0, h in (_read_stocks(name).get("stocks") or {}).items():
            k = k0 if ":" in k0 else "us:" + k0
            base, f = SEG.get(k), FIN.get(k)
            if not base or not f or not h.get("cum") or f.get("freq") != "Q":
                continue
            bpts = base.get("pts") or []
            if not bpts or not all(re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) for r in bpts):
                continue
            names = list(base["names"])
            bkeys = {seg_key(n) for n in names}
            fin = [(date.fromisoformat(p["end"]), p["rev"]) for p in f.get("points") or [] if p.get("end") and p.get("rev")]

            def rev_at(d):
                c = min(fin, key=lambda x: abs((x[0] - d).days), default=None)
                return c[1] if c and abs((c[0] - d).days) <= 20 and c[1] > 0 else None
            changed = 0
            for _ax, rows_c in h["cum"].items():
                for ck, arow in rows_c.items():
                    ce, _, cq = ck.partition("|")
                    if cq != "4" or ce < "2018-01-01":
                        continue
                    d4 = date.fromisoformat(ce)
                    yrow = next((v for ck2, v in rows_c.items() if ck2.endswith("|3")
                                 and 70 <= (d4 - date.fromisoformat(ck2[:10])).days <= 115), None)
                    if not yrow:
                        continue
                    a = {seg_key(n): (n, v) for n, v in arow.items() if v}
                    tot = sum(v for _n, v in a.values())
                    for kk in [kk for kk, (_n, v) in a.items()               # 소계: 나머지 전부의 합, 또는 나머지에서 한 줄 뺀 합
                               if len(a) >= 3 and any(abs(v - (tot - v - x)) < 1 for x in [0] + [w for k2, (_m, w) in a.items() if k2 != kk])]:
                        a.pop(kk)
                    y = {seg_key(n): v for n, v in yrow.items() if v}
                    # 같은 값이 두 이름으로(이름을 바꾼 해 — 캐터필러 2023: Energy&Transportation = Power&Energy) — 9개월 줄에 있는 이름을 남긴다
                    for kk in [kk for kk, (_n, v) in a.items() if kk not in y
                               and any(k2 != kk and abs(w - v) < 1 for k2, (_m, w) in a.items())]:
                        a.pop(kk)
                    # 이름만 바꾼 부문 하나(연간에만 있는 큰 줄 하나 ↔ 9개월에만 있는 큰 줄 하나) — 짝지어 뺀다. 아래 비율 검산이 지킨다.
                    big = 0.02 * sum(v for _n, v in a.values())
                    only_a = [kk for kk, (_n, v) in a.items() if kk not in y and v >= big]
                    only_y = [kk for kk, v in y.items() if kk not in a and v >= 0.02 * sum(y.values())]
                    if len(only_a) == 1 and len(only_y) == 1:                 # 이름은 그 해 분기들이 쓰던 쪽(9개월 줄)을 따른다 — 이웃 분기와 이어지게
                        yn = next(n for n in yrow if seg_key(n) == only_y[0])
                        a[only_y[0]] = (yn, a.pop(only_a[0])[1])
                    # 자잘한 줄(연간의 2% 미만)이 9개월 줄에 없거나 뺀 값이 0 이하면 그 줄만 양쪽에서 뺀다(연간에만 실리는 'Other' · 재분류된 'All Other')
                    for kk in [kk for kk, (_n, v) in a.items() if v < big and (kk not in y or v - y[kk] <= 0)]:
                        a.pop(kk)
                    if len(a) < 2 or not set(a) <= set(y) or 2 * len(set(a) & bkeys) < len(a):
                        continue                                              # 9개월 줄과 이름이 안 맞거나, 화면과 다른 축
                    d = {n: v - y[kk] for kk, (n, v) in a.items()}
                    if any(v <= 0 for v in d.values()):
                        continue
                    rev4 = rev_at(d4)
                    rev9 = [rev_at(d4 - timedelta(days=back)) for back in (91, 182, 273)]
                    if not rev4 or not all(rev9):
                        continue
                    r9 = sum(y[kk] for kk in a) / sum(rev9)
                    if abs(sum(d.values()) / rev4 / r9 - 1) > 0.02:
                        continue
                    # **앞(또는 뒤) 분기와 같은 부문 구성일 때만** 넣는다 — 다른 층위·다른 표기의 줄(에머슨의 그룹 합계, 시스코의 옛 표기)을
                    # 끼우면 뒤 단계가 이웃 분기를 '옛 기준'으로 보고 지운다(시험 빌드에서 97칸을 잃었다). 이웃에만 있는 줄은 자잘할 때(3% 미만)만 봐준다.
                    def same_basis(days):
                        nb = next((r for r in bpts if abs((d4 - date.fromisoformat(r[0])).days - days) <= 20), None)
                        if not nb:
                            return False
                        nd = {seg_key(names[i]): v for i, v in enumerate(nb[1:]) if v and v > 0}
                        dk = {seg_key(n): v for n, v in d.items()}
                        if not nd or not set(dk) <= set(nd) or sum(v for kk, v in nd.items() if kk not in dk) > 0.03 * sum(nd.values()):
                            return False
                        # 부문마다도 이웃 분기의 0.4~2.5배 안 — 합은 맞는데 연간 줄에서 두 부문이 뒤바뀐 회사가 있다(필립스66 4Q19 정유 344억)
                        if not all(0.4 * nd[kk] <= v <= 2.5 * nd[kk] for kk, v in dk.items() if nd[kk] >= 0.05 * sum(nd.values())):
                            return False
                        # 화면의 이웃 분기와 같은 기준(합 ÷ 총매출이 3% 안) — 누계 줄만 상계 전 총액인 회사(필립스66)는 넣으면 그 칸만 튄다
                        nrev = rev_at(date.fromisoformat(nb[0]))
                        return bool(nrev) and abs((sum(dk.values()) / rev4) / (sum(nd.values()) / nrev) - 1) <= 0.03
                    if not (same_basis(91) or same_basis(-91)):
                        continue
                    cur = next((r for r in bpts if abs((date.fromisoformat(r[0]) - d4).days) <= 20), None)
                    cur_d = {names[i]: v for i, v in enumerate(cur[1:]) if v} if cur else {}
                    if cur_d and len(cur_d) >= len(d) and abs(sum(cur_d.values()) / rev4 / r9 - 1) <= 0.02:
                        continue                                              # 지금 칸이 멀쩡하다
                    pick = {}
                    for n, v in d.items():
                        pick[next((bn for bn in names if seg_key(bn) == seg_key(n)), n)] = v
                    for n in pick:
                        if n not in names:
                            names.append(n)
                    if cur is None:
                        cur = [ce]
                        bpts.append(cur)
                    for r in bpts:
                        while len(r) < len(names) + 1:
                            r.append(None)
                    for i, n in enumerate(names):
                        cur[i + 1] = pick.get(n)
                    changed += 1
            if changed:
                bpts.sort(key=lambda r: r[0])
                base["names"], base["pts"] = names, bpts
                fixed += changed
                cos += 1
    if fixed:
        print(f"  결산 분기를 '연간 − 9개월'로 다시 만든 칸(그 해 9개월 비율로 검산): {fixed:,}칸 · {cos:,}곳")


try:
    seg_fy_fix()
except Exception as _e:                      # noqa: BLE001
    print(f"  ! 결산 분기 다시 만들기 실패: {_e!r}")
DESC = load_desc()


def load_fcst(told=None):
    """회사가 공시한 통기 예상(가이던스). 일본 결산단신 요약의 예상란에서 온다
    (scrape_fin_jp.py 의 fcst) — 회사 자신이 공시한 수치지 우리의 추정이 아니다.
    직전 예상(prev)이 같이 있으면 화면이 상향/하향 폭을 계산해 적는다. told = {시장:코드: 마지막 발표일(달력)}."""
    p = HERE / "data" / "financials_jp.json"
    if not p.exists():
        return {}
    try:
        stocks = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError) as e:
        print(f"  ! financials_jp.json (fcst) 읽기 실패: {e}")
        return {}
    out = {}
    for code, rec in stocks.items():
        f = rec.get("fcst")
        if f and (f.get("rev") or f.get("opi")):
            # financials_jp.json 의 열쇠는 이미 "jp:코드" 다(예전엔 앞에 또 붙여
            # "jp:jp:3551" 이 되어 회사 예상이 화면에 한 번도 안 떴다).
            out[code if code.startswith("jp:") else "jp:" + code] = f
    # 결산단신 요약에서 예상을 못 읽은 회사 — 가이던스 이력(data/guide_site.json, 상세창 「가이던스 변천」)의 **최신 수정치**로 메운다
    # (회원님 12/12 "컨센·가이던스 안 채워진 회사 다 채워". 엑세디 7278·다카라스탠더드 7981 은 이력엔 2027-03 예상이 있는데 연간 표가 비었다).
    # 아직 안 끝난 결산기(이번 달 이후)만. 같은 결산기 안에서는 최초 → 1Q → 2Q → 3Q 순으로 가장 뒤 것.
    try:
        gs = json.loads((HERE / "data" / "guide_site.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        gs = {}
    now_ym = date.today().strftime("%Y-%m")
    newest = lambda st: next((st[s] for s in ("3Q", "2Q", "1Q", "최초") if isinstance(st.get(s), list) and st[s] and st[s][0]), None)
    month_end = lambda fy: f"{fy}-{calendar.monthrange(int(fy[:4]), int(fy[5:]))[1]:02d}"
    n_g = 0
    for k, fys in gs.items():
        if not k.startswith("jp:") or k in out or not isinstance(fys, dict):
            continue
        live = sorted(fy for fy in fys if re.fullmatch(r"\d{4}-\d{2}", fy) and fy >= now_ym)
        if not live:
            continue
        fy = live[0]
        v = newest(fys[fy])
        if not v:
            continue
        out[k] = {"end": month_end(fy), "rev": v[0], "opi": v[1] if len(v) > 1 else None, "ni": v[2] if len(v) > 2 else None, "src": "guide_hist"}
        n_g += 1
    if n_g:
        print(f"  회사 예상: 결산단신 요약에 없어 가이던스 이력으로 메운 일본 종목 {n_g:,}")
    # **상반기** 예상이 연간인 척 들어 있는 곳(12/24 에 36곳, 거의 5월·8월 결산 — 빅카메라 3048 의 5,365억 엔은 상반기 매출이고 연간은 1조 820억)
    # — 이력에 여섯 달 뒤 끝나는 연간 예상이 있고 매출이 그 4분의 3도 안 되면 연간 것으로 바꾼다.
    n_h = 0
    for k, f in out.items():
        if not f.get("rev") or not f.get("end"):
            continue
        m = int(f["end"][:4]) * 12 + int(f["end"][5:7]) + 5
        fy = f"{m // 12}-{m % 12 + 1:02d}"
        v = newest((gs.get(k) or {}).get(fy) or {})
        if v and f["rev"] < v[0] * 0.75:
            out[k] = {"end": month_end(fy), "rev": v[0], "opi": v[1] if len(v) > 1 else None, "ni": v[2] if len(v) > 2 else None, "ts": f.get("ts")}
            n_h += 1
    if n_h:
        print(f"  회사 예상: 상반기 예상이 들어 있던 것을 연간으로 바꾼 일본 종목 {n_h:,}")
    # 결산단신 **뒤에** 낸 업적예상 수정 공시가 있으면 그것이 지금의 회사 예상이다. 실시간 사건은 나흘이면 빠져서, 그 뒤로 사이트가
    # 고치기 전 예상으로 되돌아갔다(12/24 에 65곳). 이력의 _r = [낸 날짜, [매출, 영업이익, 순이익]] — 원문 XBRL 78건과 모두 같았다.
    # 예상에 날짜가 없으면(이력에서 메운 289곳) 달력의 마지막 발표일로 가른다. 그날 함께 낸 수정이 이력과 다르면 수정이 새것이다(3823).
    n_r = 0
    for k, f in out.items():
        ts = (f.get("ts") or "")[:10]
        since = ts or (told or {}).get(k, "9999")
        rs = ((gs.get(k) or {}).get("_r") or {}).get((f.get("end") or "")[:7]) or []
        for day, (rev, opi, ni) in (r for r in rs if r[0] > since or r[0] == since and not ts):
            g = out[k]
            rev = g.get("rev") if rev is None else rev
            out[k] = {**g, "rev": rev, "opi": opi, "ni": ni, "ts": day,
                      "prevRev": g.get("rev") if g.get("rev") != rev else g.get("prevRev"),
                      "prevOpi": g.get("opi") if g.get("opi") != opi else g.get("prevOpi")}
        n_r += out[k] is not f
    if n_r:
        print(f"  회사 예상: 결산단신 뒤의 업적예상 수정으로 바꾼 일본 종목 {n_r:,}")
    return out


# 공시 원문에서 옮긴 한국어 실적 코멘트 — {키: {"date": 발표일, "ko": 몇 줄,
# "src": 출처}}. 화면은 **그 발표가 그 종목의 가장 최근 발표일 때만** 낸다
# (briefBlock 이 발표일로 가른다). 원문 수집은 scrape_pr_us.py(미국 8-K
# 보도자료) 등이 하고, 한국어는 descriptions.py 처럼 사람이(세션에서 일괄로) 쓴다.
try:
    from briefs import BRIEFS
except ImportError:
    BRIEFS = {}


def _median(xs):
    s = sorted(xs)
    return s[len(s) // 2] if s else 0.0


SEG_SNAP = 20        # 부문 종료일과 총매출 종료일이 이만큼 안이면 같은 분기로 본다


def seg_align(pts, fin_rec):
    """부문 점마다 (분기 이름, 그 분기 총매출) 을 붙인다.

    **종료일이 소스마다 며칠씩 어긋난다.** SEC 벌크는 ddate 를 월말로 반올림해
    싣는다 — 엔비디아의 1월 28일 결산이 1월 31일로 온다. 그대로 대보면 총매출
    쪽 점과 하나도 안 맞아서 검산도 못 하고 이름도 따로 매기게 된다.

    스무 날 안에 있는 총매출 점을 같은 분기로 보고, **그쪽이 이미 매긴 이름을
    그대로 쓴다.** 그 이름은 SEC 프레임과 unstack 까지 거친 것이라 여기서 다시
    어림하는 것보다 옳다. 맞는 점이 없으면 종료일에서 어림해 매긴다.
    """
    # 이름은 **화면 실적 차트가 쓰는 이름**(pack_fin)으로 — 반기 회사는 1H25·2H25 다. 소스의 원래 이름(2Q25·4Q25)을
    # 쓰면 부문 차트만 분기 이름이 되어 사이가 빈 것처럼 보이고 YoY 도 못 짝짓는다(홍콩 1,248곳, 11/01).
    raw = (fin_rec or {}).get("points") or []
    # **짝은 종료일로 짓는다, 순번이 아니라**(12/24) — pack_fin 은 겹친 점을 지우므로(dedup_points) 순번으로 지으면 그 뒤 이름이 모두
    # 한 분기씩 앞섰다. 소노스 사업부 「3Q26」 칸에 2Q26 값이 섰고, 그런 사업부·지역 차트가 55곳이었다.
    e2l = (pack_fin(fin_rec).get("_e2l") or {}) if fin_rec else {}
    e2l = {date.fromisoformat(e): lab for e, lab in e2l.items()}
    fp = []
    for p in raw:
        if not p.get("end"):
            continue
        try:
            d = date.fromisoformat(p["end"])
            near = min(e2l, key=lambda e: abs((e - d).days), default=None)     # 지워진 점은 가장 가까운 남은 점의 이름
            fp.append((d, dict(p, label=e2l[near] if near else p.get("label"))))
        except ValueError:
            pass
    fp.sort(key=lambda x: x[0])

    out = []
    for r in pts:
        try:
            d = date.fromisoformat(r[0])
        except (ValueError, TypeError):
            out.append((str(r[0]), None))
            continue
        best = None
        for fd, p in fp:
            gap = abs((fd - d).days)
            if gap <= SEG_SNAP and (best is None or gap < best[0]):
                best = (gap, p)
        if best:
            p = best[1]
            out.append((p.get("label") or q_label(r[0]), p.get("rev")))
        else:
            out.append((q_label(r[0]), None))
    return out


SEG_FIXED = {"fixed": 0, "dropped": 0, "who": []}


def seg_unannual(pts, aligned):
    """**한 칸만 몇 배로 튄 부문 값을 고친다**(회원님 11/01, 에스티로더 2Q26). 결산 분기 칸에 연간(또는 누계) 값이
    그대로 들어오는 소스가 있다 — 스킨케어 7,338 = 앞 세 분기 + 4분기. 그 칸의 '부문 합 ÷ 총매출'이 그 회사의
    평소 비율보다 1.6배 넘게 크면 이상한 칸이다.
      * 4배 언저리(3.3~4.7) + 바로 앞 세 분기가 있으면 → 연간 − 앞 세 분기
      * 2배 언저리(1.7~2.3) + 바로 앞 분기가 있으면 → 누계 − 앞 분기
    고친 값의 합이 평소 비율의 ±25% 안에 들어올 때만 쓰고, 아니면 그 칸을 뺀다(틀린 칸보다 빈칸이 낫다)."""
    rat = [sum(v or 0 for v in r[1:]) / rev for r, (_l, rev) in zip(pts, aligned) if rev]
    if len(rat) < 4:
        return pts, aligned
    # '평소 비율'은 믿을 만한 칸(부문 합이 총매출의 0.5~3배)으로만 잡는다. 옛 이력에 단위가 어긋난 칸(합이 총매출의
    # 25배·100배·613배 — 일본 몇몇 회사의 EDINET 이력)이 섞여 있으면 그것이 기준을 끌고 가 멀쩡한 칸을 튄 것으로 봤다.
    ok = [x for x in rat if 0.5 <= x <= 3.0]
    base0 = _median(ok) if len(ok) >= 3 else 1.0
    # **평소 비율은 같은 기준(값이 있는 부문이 같은 칸)끼리 잰다(11/02).** 사업부 개편 전 옛 기준을 남기면서, 옛 기준(합 = 총매출)과 새 기준
    # (인텔: 파운드리 내부 매출이 섞여 합이 2.3배)의 비율이 다르다 — 전체 중앙값 하나로 재면 새 기준 칸이 통째로 '튄 칸'으로 빠졌다.
    rr = [(sum(v or 0 for v in r[1:]) / rev) if rev else None for r, (_l, rev) in zip(pts, aligned)]
    sig = [frozenset(j for j, v in enumerate(r[1:]) if v is not None) for r in pts]   # 그 칸에 값이 있는 부문들 = 그 칸의 기준
    grp = {}
    for i, g in enumerate(sig):
        if rr[i] is not None and 0.5 <= rr[i] <= 3.0:
            grp.setdefault(g, []).append(rr[i])

    def base_at(i):
        w = grp.get(sig[i]) or []
        return _median(w) if len(w) >= 3 else base0
    out_p, out_a = [], []
    for i, (r, (lab, rev)) in enumerate(zip(pts, aligned)):
        if not rev:
            out_p.append(r); out_a.append((lab, rev)); continue
        base = base_at(i)
        if 0.93 <= sum(v or 0 for v in r[1:]) / rev <= 1.12:   # 합이 총매출과 거의 같다 — 멀쩡한 칸이다(평소 비율이 반쪽 칸에
            out_p.append(r); out_a.append((lab, rev)); continue  # 끌려 내려간 회사에서 멀쩡한 칸이 '튄 칸'으로 빠졌다, 11/04 CAT)
        k = sum(v or 0 for v in r[1:]) / rev / base
        if k < 0.25:                         # 합이 총매출의 4분의 1도 안 되는 칸 — 단위가 어긋난 칸이다
            SEG_FIXED["dropped"] += 1
            continue
        if k <= 1.6:
            out_p.append(r); out_a.append((lab, rev)); continue
        back = 3 if 3.3 <= k <= 4.7 else 1 if 1.7 <= k <= 2.3 else 0
        prev = out_p[-back:] if back and len(out_p) >= back else []
        fixed = None
        if prev:
            fixed = [r[0]] + [(r[j] - sum((q[j] or 0) for q in prev)) if r[j] is not None else None
                              for j in range(1, len(r))]
            ks = sum(v or 0 for v in fixed[1:]) / rev / base
            if not (0.75 <= ks <= 1.25) or any(v is not None and v < 0 for v in fixed[1:]):
                fixed = None
        if fixed:
            out_p.append(fixed); out_a.append((lab, rev)); SEG_FIXED["fixed"] += 1
        else:
            SEG_FIXED["dropped"] += 1
        SEG_FIXED["who"].append(lab)
    return out_p, out_a


SEG_PART = [0]
SEG_BADREV = [0]


def seg_partition(names, pts, aligned):
    """**한 축에 나눔이 둘 겹친 회사**는 총매출과 맞는 나눔 하나만 남긴다(11/05). 조에티스는 제품 축 아래 축종별(반려동물·가축)과
    치료군별(구충제·백신…)이 함께 실려 합이 총매출의 몇 배였고, 로우스는 '제품' 합계와 그 아래 품목이 나란히 있었다.
    부문 합이 평소 총매출의 1.6배를 넘는 회사만 — 이름 조합 가운데 분기마다 합이 총매출과 2% 안으로 맞는(70% 이상의 분기)
    조합을 찾아, 맞는 분기가 가장 많고 같으면 더 잘게 나눈 조합을 쓴다. 못 찾으면 그대로 둔다(뒤의 검사가 거른다)."""
    from itertools import combinations
    n = len(names)
    rows = [(r, rev) for r, (_l, rev) in zip(pts, aligned) if rev and rev > 0]
    if n < 3 or n > 12 or len(rows) < 4:
        return names, pts
    rat = sorted(sum(v for v in r[1:] if v) / rev for r, rev in rows)
    if rat[len(rat) // 2] <= 1.6:
        return names, pts
    best = None
    for size in range(2, n):
        for sub in combinations(range(n), size):
            hit = tot = 0
            for r, rev in rows:
                vals = [r[j + 1] if j + 1 < len(r) else None for j in sub]
                if sum(1 for v in vals if v) < 2:
                    continue
                tot += 1
                hit += abs(sum(v for v in vals if v) / rev - 1) <= 0.02
            if tot >= 4 and hit >= 0.7 * tot:
                key = (hit, size)
                if best is None or key > best[0]:
                    best = (key, sub)
    if not best:
        return names, pts
    sub = best[1]
    SEG_PART[0] += 1
    return [names[j] for j in sub], [[r[0]] + [r[j + 1] if j + 1 < len(r) else None for j in sub] for r in pts]


SEG_ROWDUP = [0]
SEG_COLDUP = [0]


def seg_col_dedupe(names, pts):
    """**나란히 실리는 거의 같은 두 줄은 한 줄로**(11/05 레즈메드 'Software As Service' 와 '…Before Deferred Revenue
    Adjustment' 는 분기마다 1~2% 차이로 함께 실린다). 함께 실린 분기가 셋 이상이고 그 모든 분기에서 2% 안이면 값이 적은
    쪽 줄을 지우고, 그 줄에만 있던 분기는 남는 줄의 빈칸에 옮긴다."""
    n = len(names)
    col = lambda j: [r[j + 1] if j + 1 < len(r) else None for r in pts]   # noqa: E731
    gone = set()
    for a in range(n):
        for b in range(a + 1, n):
            if a in gone or b in gone:
                continue
            ca, cb = col(a), col(b)
            both = [(x, y) for x, y in zip(ca, cb) if x and y and x > 0 and y > 0]
            if len(both) < 3 or any(abs(x - y) > 0.02 * max(x, y) for x, y in both):
                continue
            na, nb = sum(1 for x in ca if x), sum(1 for y in cb if y)
            keep, drop = (a, b) if na >= nb else (b, a)
            for r in pts:
                while len(r) < n + 1:
                    r.append(None)
                if r[keep + 1] is None and r[drop + 1] is not None:
                    r[keep + 1] = r[drop + 1]
                r[drop + 1] = None
            gone.add(drop)
    if not gone:
        return names, pts
    SEG_COLDUP[0] += 1
    ks = [j for j in range(n) if j not in gone]
    return [names[j] for j in ks], [[r[0]] + [r[j + 1] if j + 1 < len(r) else None for j in ks] for r in pts]


def seg_row_dedupe(pts, aligned):
    """**한 분기에 같은 부문이 두 번 실린 칸**을 그 칸 안에서 걷어낸다(11/05). 퀀타 3Q20 은 'Electric Power Infrastructure
    Services' 와 '…Solutions' 가 둘 다 2,108 — 이름만 바뀐 같은 부문이 한 분기에 나란히 실려 합이 매출의 2배가 됐고,
    그래서 칸째 지워졌다(레즈메드 'Devices and Masks' 660 = 'Sleep and Respiratory' 660). 같은 값 두 줄(0.5% 안)이나
    '다른 칸 둘 이상의 합'과 같은 소계 칸을 빼서, 합이 총매출의 0.9~1.15배로 들어올 때만 뺀다. 총매출을 모르면 손대지 않는다."""
    from itertools import combinations
    colsz = {}
    for r in pts:
        for j, v in enumerate(r[1:]):
            if v:
                colsz[j] = colsz.get(j, 0) + 1
    # 부문을 상계 전 총액으로 내는 회사(평소에도 합이 매출보다 큰 HPE·버크셔·길리어드)는 손대지 않는다 — 평소 비율이 1.1 밑인 회사만
    rs = sorted(sum(v for v in r[1:] if v and v > 0) / rev for r, (_l, rev) in zip(pts, aligned) if rev and rev > 0 and any(r[1:]))
    if not rs or rs[len(rs) // 2] > 1.1:
        return pts
    med = rs[len(rs) // 2]
    out = []
    for r, (_l, rev) in zip(pts, aligned):
        vals = {j: v for j, v in enumerate(r[1:]) if v and v > 0}
        s = sum(vals.values())
        if not rev or rev <= 0 or len(vals) < 3 or s / rev <= max(1.04, med * 1.04):
            out.append(r)
            continue
        drop = set()
        js = sorted(vals, key=lambda j: colsz.get(j, 0))       # 값이 적은(잠깐 쓴) 이름부터 버린다
        for a, b in combinations(js, 2):
            if a in drop or b in drop:
                continue
            if abs(vals[a] - vals[b]) <= 0.005 * max(vals[a], vals[b]):
                drop.add(a if colsz.get(a, 0) <= colsz.get(b, 0) else b)
        rest = [j for j in vals if j not in drop]
        for j in sorted(rest, key=lambda j: -vals[j]):           # 소계: 남은 다른 칸 몇 개의 합과 0.5% 안
            others = [o for o in rest if o != j and o not in drop]
            hit = False
            for k in range(2, min(len(others), 6) + 1):
                for sub in combinations(others, k):
                    if abs(sum(vals[o] for o in sub) - vals[j]) <= 0.005 * vals[j]:
                        hit = True
                        break
                if hit:
                    break
            if hit:
                drop.add(j)
        s2 = sum(v for j, v in vals.items() if j not in drop)
        if drop and abs(s2 / rev - med) <= 0.05 and abs(s2 / rev - med) < abs(s / rev - med):   # 걷어낸 뒤 평소 비율로 돌아올 때만
            r = [r[0]] + [None if (j in drop) else v for j, v in enumerate(r[1:])]
            SEG_ROWDUP[0] += 1
        out.append(r)
    return out


SEG_RESID = [0]


def seg_residual(pts, aligned):
    """**한 부문만 빈 칸은 '총매출 − 나머지 부문'으로 채운다**(11/05 AMD: 해마다 4분기에 두 부문 중 하나만 있었다 — 결산 분기를
    '연간 − 앞 세 분기'로 되살리다 한 부문만 실패한다). 회사가 낸 두 값(총매출·나머지 부문)의 뺄셈이라 지어낸 값이 아니다.
    조건을 좁게 건다 — 앞·뒤 분기가 둘 다 '부문 합 = 총매출'(0.6% 안)이고, 그 두 분기에 값이 있던 부문 중 이 칸에 빈 것이 정확히
    하나, 계산한 값이 앞·뒤 값의 0.5~2배일 때만. 상계·기타가 따로 있는 회사는 앞·뒤 합이 총매출과 안 맞아 저절로 빠진다."""
    out = [list(r) for r in pts]
    revs = [rv for _l, rv in aligned]
    def full(i):
        if i < 0 or i >= len(out) or not revs[i]:
            return None
        sm = sum(v for v in out[i][1:] if v)
        return {j for j, v in enumerate(out[i][1:]) if v} if abs(sm / revs[i] - 1) <= 0.006 else None
    for i, r in enumerate(out):
        rev = revs[i]
        if not rev:
            continue
        a, b = full(i - 1), full(i + 1)
        if a is None or b is None or a != b:
            continue
        have = {j for j, v in enumerate(r[1:]) if v}
        miss = a - have
        if len(miss) != 1 or not have or not have <= a:
            continue
        j = miss.pop()
        v = rev - sum(r[k + 1] for k in have)
        nb = [out[i - 1][j + 1], out[i + 1][j + 1]]
        if v > 0 and all(0.5 * x <= v <= 2 * x for x in nb):
            while len(r) <= j + 1:
                r.append(None)
            r[j + 1] = v
            SEG_RESID[0] += 1
    return out


def seg_fit(rec, fin_rec):
    """부문 합을 총매출과 대보고, **두 배로 부푼 것만** 걸러낸다.

    처음에는 안 맞는 부문을 하나씩 빼서 총매출에 맞추게 했다. 그게 더 나빴다.
    실제 자료를 대보니 어긋나는 이유가 넷인데 셋은 부문 잘못이 아니었다.

    - 웨이스트매니지먼트: 부문을 **상계 전 총액**으로 낸다. 늘 8% 넘친다. 정상이다.
    - 존슨컨트롤스: 부문은 멀쩡한데 **총매출 쪽이 틀렸다**(6,442 -> 1,004 -> 447).
    - 캐터필러: 부문 이름이 깔끔히 바뀐 정상 케이스인데 총매출 오류에 휘말렸다.
    - 버텍스: 같은 이름이 표에 두 줄 있어 정확히 두 배가 됐다. 이건 진짜 잘못인데
      **수집기에서 고쳤다**(`parse()` 가 이름 중복을 걸러낸다).

    맞추려 든 결과 웨이스트매니지먼트는 가장 큰 부문(Collection)이 빠져 37%만
    남았다. 매출 대부분이 사라진 그림이 어긋난 그림보다 나을 리 없다.

    그래서 지금은 **부문을 지우지 않는다.** 총매출을 25% 넘게 웃도는 분기가
    과반이면 — 같은 줄이 두 번 실린 신호다 — 그 종목만 통째로 싣지 않는다.
    총매출 자체가 못 미더울 수 있으므로 어림한 어긋남으로는 판단하지 않는다.

    돌려주는 값: (이름, 점, 총매출 대비 비율) — 못 쓰겠으면 None.
    비율은 분기마다 고르게 나올 때만 준다. 들쭉날쭉하면 대볼 총매출이 못 미더운
    것이라 None 이다.
    """
    names = list(rec.get("names") or [])
    pts = [r for r in rec.get("pts") or [] if r and r[0]]
    if len(names) < 2 or len(pts) < 2:
        return None

    aligned = seg_align(pts, fin_rec)
    # **총매출이 틀린 회사는 총매출로 사업부를 거르지 않는다**(11/05 휴매나: 우리 총매출이 분기 10~40억 달러로 널뛰는데
    # 사업부는 300억대로 고르다 — 보험료가 빠진 '고객 계약 매출'만 잡혔다). 부문 합 ÷ 총매출이 2.5 배를 넘고 분기마다
    # 1.8 배 넘게 흔들리면 대볼 잣대가 망가진 것이라, 그 잣대로 칸을 지우던 뒤 단계(한 칸 튐·국소 비율)에 총매출을 안 넘긴다.
    _rs = sorted(sum(v for v in r[1:] if v and v > 0) / rev for r, (_l, rev) in zip(pts, aligned)
                 if rev and rev > 0 and any(v for v in r[1:]))
    if len(_rs) >= 6 and _rs[len(_rs) // 2] > 2.5 and _rs[-2] / max(_rs[1], 1e-9) > 1.8:
        aligned = [(lab, None) for lab, _rev in aligned]
        SEG_BADREV[0] += 1
    names, pts = seg_partition(names, pts, aligned)
    names, pts = seg_col_dedupe(names, pts)
    pts = seg_row_dedupe(pts, aligned)
    pts = seg_residual(pts, aligned)
    pts, aligned = seg_unannual(pts, aligned)
    shared = [(r, rev) for r, (_lab, rev) in zip(pts, aligned) if rev]
    if len(shared) < 4:
        return names, pts, aligned, None       # 대볼 총매출이 없다. 그대로 싣는다.

    rs = sorted(sum(v or 0 for v in r[1:]) / rev for r, rev in shared)
    # 한 분기가 튀는 것으로 판을 뒤집지 않도록 위아래를 조금 깎고 본다.
    lo, hi = rs[len(rs) // 10], rs[-1 - len(rs) // 10]
    med = _median(rs)

    # **넘치는 이유가 둘인데, 하나만 잘못이다.**
    #   (1) 같은 표가 두 벌 실렸다 — 부문을 제품축·지역축으로 두 번 쪼갠 것을
    #       함께 담았거나 같은 줄이 두 번 있다. 그러면 합이 총매출의 **정확히**
    #       두 배(네 배)가 되고 분기마다 그 값이 흔들리지 않는다. 실측: 테이크투
    #       4.00(퍼짐 0.00) · 워터스 2.00(0.00) · 사우스웨스트 1.99(0.00) ·
    #       위스콘신에너지 2.03(0.03).
    #   (2) 부문을 **상계 전 총액**으로 낸다 — 부문끼리 판 것이 섞여 있어 합이
    #       총매출보다 크다. 정상 공시다. 실측: 엑슨 1.40 · 비자 1.38 ·
    #       유나이티드헬스 1.36 · 인텔 1.29 · 셰브런 2.25 · 길리어드 2.65.
    #       배수가 어중간하고, 회사마다 값이 제각각이다.
    # 예전에는 "1.25 넘고 고르면 버린다"로 둘을 한꺼번에 버렸다. 그 바람에
    # 엑슨·비자·인텔·셰브런·유나이티드헬스를 포함한 **134종목이 통째로 사라졌다.**
    # 지금은 (1)만 버린다 — 정수배에 바짝 붙고 퍼짐이 거의 없을 때.
    k = round(med)
    if k >= 2 and abs(med - k) <= 0.06 and hi - lo <= 0.15:
        return None                            # 같은 표가 두 벌이다. 싣지 않는다.

    # "총매출의 몇 %" 는 두 수치가 서로 아귀가 맞을 때만 적는다. 흔들리는데
    # 적으면 틀린 근거로 적는 셈이다. 100%를 넘는 값도 그대로 적는다 —
    # 부문끼리 주고받은 것이 섞였다는 뜻이고, 숨기면 막대 높이를 총매출로
    # 오해한다.
    return names, pts, aligned, (med if hi - lo < 0.10 else None)


SEG_KEEP = 40        # 1Q18 부터(회원님 11/02: "제품별 지역별도 1Q18 부터 쭉") — 스무 분기로 잘라 2021년부터였다


def lab_key(lab):
    """'3Q26'·'1H26' -> 차례를 견줄 열쇠."""
    m = re.match(r"(\d)([QH])(\d\d)", lab or "")
    if not m:
        return (0, 0)
    n = int(m.group(1)) * (2 if m.group(2) == "H" else 1)
    return (int(m.group(3)), n)


def drop_part_totals(rec):
    """**다른 부문 몇 개의 합**과 같은 줄을 뺀다(소계). 수집기의 drop_subtotals 는 '나머지 전부의 합'만 봐서
    애플 제품 축의 「Product」(= 아이폰+맥+아이패드+웨어러블, 「Service」 는 따로)가 남아 막대가 부풀었다(11/02).
    값이 있는 칸의 60% 이상에서 0.5% 안으로 맞고 칸이 넷 이상일 때만 소계로 본다. 부문이 넷 미만이면 손대지 않는다."""
    from itertools import combinations
    names, pts = list(rec.get("names") or []), rec.get("pts") or []
    if len(names) < 4 or len(names) > 12:
        return rec
    col = lambda j: [r[j + 1] if j + 1 < len(r) else None for r in pts]   # noqa: E731
    changed = False
    for _ in range(2):
        drop = None
        for j in range(len(names)):
            # 이 함수가 빌드 시간의 절반이었다(12/24). 결과는 그대로 두고 **떨어질 게 정해진 조합만** 일찍 버린다:
            # 값이 있는 줄만 보고, 겹치는 칸이 넷 미만인 부문은 빼고, 어긋난 칸이 40%를 넘으면 그만 센다.
            rows = [(v, r) for v, r in zip(col(j), pts) if v]
            if len(rows) < 4:
                continue
            others = [o for o in range(len(names)) if o != j
                      and sum(1 for _v, r in rows if o + 1 < len(r) and r[o + 1] is not None) >= 4]
            most = 0.4 * len(rows) + 1e-6
            for size in range(2, min(len(names) - 1, len(others) + 1)):
                for sub in combinations(others, size):
                    hit = tot = 0
                    for v, r in rows:
                        parts = [r[o + 1] if o + 1 < len(r) else None for o in sub]
                        if None in parts:
                            continue
                        tot += 1
                        hit += abs(sum(parts) - v) <= abs(v) * 0.005
                        if tot - hit > most:
                            break
                    if tot >= 4 and hit / tot >= 0.6:
                        drop = j
                        dsub = sub
                        break
                if drop is not None:
                    break
            if drop is not None:
                break
        if drop is None:
            break
        # **세부 칸이 없는 분기의 소계는 남긴다**(11/05 레즈메드 2018~2021: 'Devices and Masks' 한 칸만 있는 분기에서 그 칸까지
        # 지워 열두 분기가 SaaS 한 줄만 남았다). 세부가 하나라도 있는 분기에서만 소계를 비우고, 다 비면 줄째 뺀다.
        pts = [list(r) for r in pts]
        for r in pts:
            if drop + 1 < len(r) and r[drop + 1] is not None and \
                    any(o + 1 < len(r) and r[o + 1] is not None for o in dsub):
                r[drop + 1] = None
        if any(drop + 1 < len(r) and r[drop + 1] is not None for r in pts):
            changed = True
            break                                           # 남긴 소계가 있으면 더 찾지 않는다(같은 칸을 또 소계로 잡지 않게)
        names = names[:drop] + names[drop + 1:]
        pts = [r[:drop + 1] + r[drop + 2:] for r in pts]
    if len(names) == len(rec.get("names") or []) and not changed:
        return rec
    return dict(rec, names=names, pts=pts)


SEG_ODD = [0]


def merge_same_key(rec):
    """표기만 다른 같은 부문을 한 줄로(11/15 패스트리테일링: 'UNIQLO Japan' 과 'UNIQLOJAPAN' 이 두 줄로 서서 한쪽은 옛 기준으로 밀렸다).
    열쇠(seg_key — 대소문자·띄어쓰기·and 를 지운 것)가 같고, **같은 분기에 둘 다 값이 있으면 1% 안에서 같을 때만** 합친다. 먼저 나온 이름을 남긴다."""
    try:
        names = list(rec.get("names") or [])
        pts = rec.get("pts") or []
        first, drop = {}, {}
        for i, n in enumerate(names):
            k = seg_key(str(n))
            if not k or re.search(r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]", str(n)):     # 일본어·중국어 이름은 열쇠가 글자를 지워 버린다(ECマーケットプレイス… 셋이 한 열쇠) — 안 합친다
                continue
            if k in first:
                j = first[k]
                ok = all(r[1 + i] in (None, 0) or r[1 + j] in (None, 0) or abs(r[1 + i] - r[1 + j]) <= 0.01 * max(abs(r[1 + i]), abs(r[1 + j]))
                         for r in pts if len(r) > 1 + max(i, j))
                if ok:
                    drop[i] = j
            else:
                first[k] = i
        if not drop:
            return rec
        new_pts = []
        for r in pts:
            r = list(r)
            for i, j in drop.items():
                if len(r) > 1 + max(i, j) and r[1 + j] in (None, 0) and r[1 + i] not in (None, 0):
                    r[1 + j] = r[1 + i]
            new_pts.append([r[0]] + [v for c, v in enumerate(r[1:]) if c not in drop])
        return {**rec, "names": [n for c, n in enumerate(names) if c not in drop], "pts": new_pts}
    except Exception:                                    # noqa: BLE001 — 모양이 다른 기록은 그대로 둔다
        return rec


SPARSE_Q = [True]


def hand_labs(key, ax):
    """손으로 칸을 고친 분기(data/fix_cells.json 의 cells) — 바탕 줄을 `pack_seg` 가 먼저 지우면 고친 칸 하나만 덩그러니 남는다(12/25 테슬라 4Q19)."""
    global _HAND_LABS
    if _HAND_LABS is None:
        _HAND_LABS = {(k, a): {l: sum(v for v in c.values() if v) for l, c in ((r[a] or {}).get("cells") or {}).items()} for k, r in fixcells.load().items() for a in ("seg", "geo") if r.get(a)}
    return _HAND_LABS.get((key, ax)) or {}


_HAND_LABS = None


def pack_seg(rec, fin_rec, hand=()):
    """[분기 라벨, 부문1, 부문2, …]. 라벨은 총매출 쪽 것을 빌려 온다. hand: {손값이 얹힐 분기: 그 합} — 어긋나도 바탕을 지우지 않는다."""
    fin_rec = rec.get("half_fin") or fin_rec                 # 분기 회사가 부문은 반기로만 내는 곳(홍콩 — hk_seg_records)
    rec = merge_same_key(rec)
    rec = drop_part_totals(rec)
    fit = seg_fit(rec, fin_rec)
    if not fit:
        return None
    names, pts, aligned, med = fit
    # **부문만 반기·연간으로 내는 회사**(20-F/6-K 의 외국 기업): 반기면 반기 이름(1H25·2H25)으로 — 분기 이름(2Q25·4Q25)을
    # 빌려 쓰면 사이가 빈 것처럼 보였다. 연간뿐이면(노바티스) 분기 칸에 못 앉히므로 안 그린다(11/01).
    try:
        ends = sorted(date.fromisoformat(r[0]) for r in pts if re.match(r"\d{4}-\d\d-\d\d$", str(r[0])))
        gaps = sorted((b - a).days for a, b in zip(ends, ends[1:]))
        # **띄엄띄엄 있는 분기 줄을 반기·연간으로 오해하지 않는다**(11/10 선코 SU: 보도자료에서 읽은 여섯 분기가 1Q18~1Q21 에 흩어져
        # 간격 가운뎃값이 183일 → 「1H18」 같은 반기 이름을 받아 분기 실적 차트와 짝이 안 맞았다). 간격만으로는 '반기 값'과 '구멍 난 분기 값'을
        # 못 가른다. **보도자료 줄(load_fpi_seg 가 `fpiq` 로 표시)만** 믿는다 — 석 달 칸에서 읽었고 합이 그 분기 총매출과 맞은 줄이다.
        # 모든 줄에 넓히면 안 된다(해 봤다: 137곳이 바뀌고 반기·연간 값이 분기 이름을 받았다). 줄마다 합이 그 분기 총매출의 ±10% 일 때만.
        rat = [sum(v for v in r[1:] if v) / rev for r, (_l, rev) in zip(pts, aligned) if rev and rev > 0]
        if rec.get("fpiq") and len(rat) == len(pts) and all(0.9 <= x <= 1.1 for x in rat):
            gaps = []
        # **분기 값인 것이 숫자로 확실하면 분기 이름 그대로**(11/16 SHOEI 7839: 회사가 1·3분기에만 부문을 내서 간격이 반년 → 「2H23」 같은
        # 반기 이름을 받았다). 총매출이 분기로 오고(freq Q) **모든 줄의 합이 그 분기 총매출과 3% 안**일 때만 — 반기 값이면 합이 두 배라 안 걸린다.
        if SPARSE_Q[0] and (fin_rec or {}).get("freq") == "Q" and len(rat) == len(pts) >= 4 and all(0.97 <= x <= 1.03 for x in rat):
            fe = sorted(date.fromisoformat(p_["end"]) for p_ in (fin_rec.get("points") or [])[-12:] if p_.get("end"))
            fg = sorted((y - x).days for x, y in zip(fe, fe[1:]))
            if fg and fg[len(fg) // 2] <= 120:           # 총매출이 정말 석 달 간격일 때만(반기 회사인데 freq 가 Q 로 적힌 허치메드·스미스앤드네퓨는 그대로)
                gaps = []
        if len(gaps) >= 2 and gaps[len(gaps) // 2] > 250:
            return None
        if len(gaps) >= 2 and 150 <= gaps[len(gaps) // 2] <= 220 and not all(re.search("H", l or "") for l, _ in aligned):
            # 3월 끝 줄을 1H 로 부르는 것(h_label 의 85일)은 총매출도 반기인 회사만 — 분기 회사면 석 달 값일 수 있다(브리지스톤 1분기 지역 매출)
            back = 85 if half_yearly((fin_rec or {}).get("points") or []) else 90
            aligned = [(h_label(r[0], back=back) if re.match(r"\d{4}-\d\d-\d\d$", str(r[0])) else lab, rev)
                       for r, (lab, rev) in zip(pts, aligned)]
    except ValueError:
        pass
    # 값은 정수로 눕힌다. 부문 수치는 원 단위까지 의미가 없는데 '10863000000.0'
    # 처럼 실으면 종목마다 몇백 바이트씩 늘어난다.
    rows = [[lab] + [int(v) if v else None for v in r[1:]]
            for r, (lab, _rev) in zip(pts, aligned)]
    # **같은 분기 이름이 두 줄이면 하나로**(11/02, 마이크론). 종료일이 월말로 반올림된 다른 소스 줄(값은 'All Other' 0 하나)이
    # 같은 분기 이름을 받아, 화면이 뒤엣것(빈 줄)을 써서 최근 분기 부문이 통째로 사라졌다. 칸마다 값이 있는 쪽을 쓴다.
    byl, order = {}, []
    for r in rows:
        if r[0] not in byl:
            byl[r[0]] = list(r); order.append(r[0])
        else:
            byl[r[0]] = [r[0]] + [a if a is not None else b for a, b in zip(byl[r[0]][1:], r[1:])]
    rows = [byl[l] for l in order if any(v is not None for v in byl[l][1:])]
    rows = [r for i, r in enumerate(rows) if i >= len(rows) - SEG_KEEP or "17" <= str(r[0])[-2:] <= "60"]     # 1Q17 부터는 늘 남긴다(1Q18 전년비) — 1Q27 이 되면 40분기로는 모자란다
    # **합이 평소와 12% 넘게 어긋난 칸은 뺀다**(메리어트 결산 분기 0.82·1.16배 — 연간 − 9개월이 어긋난 칸)(11/02, 루멘텀 2Q26: 부문 하나에 연간 − 9개월이 엉뚱하게 앉아 1,354 > 매출 1,006,
    # 나머지 부문은 빈칸). 잣대는 그 회사의 '부문 합 ÷ 총매출' 중앙값 — 상계 전 총액으로 내는 회사(1.3배)도 그대로 통과한다.
    revs = {lab: rv for lab, rv in aligned if rv}
    rat = {r[0]: sum(v for v in r[1:] if v) / revs[r[0]] for r in rows if revs.get(r[0])}
    if len(rat) >= 4:
        # 잣대는 **그 칸 앞뒤 넉 분기의 중앙값**(11/04) — 회사 전체 중앙값으로 재면 공시 방식을 바꾼 뒤(ADM·에머슨·차터가 부문 매출을
        # 상계 전 총액으로 바꾼 뒤)의 최근 분기가 통째로 '어긋난 칸'이 되어 지워져, 사업부 그림이 2023년에서 끊겼다.
        labs = [r[0] for r in rows if r[0] in rat]
        bad = set()
        for i, l in enumerate(labs):
            nb = [rat[labs[j]] for j in range(max(0, i - 4), min(len(labs), i + 5)) if j != i]
            if len(nb) < 3:
                continue
            mid = sorted(nb)[len(nb) // 2]
            # 합이 총매출과 거의 같은 칸(0.93~1.12배)은 멀쩡하다 — 앞뒤가 이상해서 걸린 것이다(11/04 MRNA).
            # 상계 전 총액으로 내는 회사(평소 1.3배↑, CVX 2.1배)는 유가 폭락 분기처럼 비율이 출렁인다 — 25% 까지 둔다.
            if 0.93 <= rat[l] <= 1.12:
                continue
            if mid > 0 and abs(rat[l] / mid - 1) > (0.25 if mid >= 1.3 else 0.12):
                bad.add(l)
        if bad and len(bad) < len(rat) / 3:
            bad -= {l for l, v in dict(hand).items() if v < 0.9 * (revs.get(l) or 0)}     # 손값만으로 매출이 다 차면 바탕은 버려도 된다
            rows = [r for r in rows if r[0] not in bad]
            SEG_ODD[0] += len(bad)
    # 값이 하나도 없는 부문은 범례에도 안 낸다
    keep = [j for j in range(len(names)) if any(r[j + 1] is not None for r in rows)]
    if len(keep) < len(names):
        names = [names[j] for j in keep]
        rows = [[r[0]] + [r[j + 1] for j in keep] for r in rows]
    # 이름은 화면 직전에 한글로 옮긴다(아는 이름만 — seg_ko). 여기서 옮겨야
    # 미국·일본·홍콩이 한 길로 지나간다.
    # 지역 축의 두 글자 대문자는 나라 코드다 — 번역 사전에 넘기면 'EC'(에콰도르)가 '전자상거래'가 된다(그란티에라 12/15).
    # 미국 주 약자와 겹치지 않는 코드는 나라 이름 표(ISO_KO)를 먼저 본다. 나머지는 예전처럼 사전으로.
    if rec.get("axis") == "지역":
        kn = [ISO_KO.get(n) or seg_ko(n) for n in names]
    else:
        kn = [seg_ko(n) for n in names]
    # 한글로 못 옮긴 이름 가운데 **문장 토막**(「これらの結果、」「前第」「…の割合」)은 부문이 아니다 — 표 옆 글을 이름으로 읽은 것이라 줄째 뺀다(11/16).
    junk = {j for j, n in enumerate(kn) if _CJK_LEFT.search(n) and _SEG_JUNK.search(n)}
    # 같은 한글 이름으로 옮겨진 두 줄(「近畿」·「近畿地方」)은 값이 겹치지 않을 때만 한 줄로 잇는다.
    first = {}
    for j, n in enumerate(kn):
        if j in junk:
            continue
        i = first.setdefault(n, j)
        if i != j and not any(r[i + 1] is not None and r[j + 1] is not None for r in rows):
            for r in rows:
                if r[i + 1] is None:
                    r[i + 1] = r[j + 1]
            junk.add(j)
    if junk and len(junk) < len(kn):
        kn = [n for j, n in enumerate(kn) if j not in junk]
        rows = [[r[0]] + [r[j + 1] for j in range(len(names)) if j not in junk] for r in rows]
    out = {"names": kn, "pts": rows}
    # 어느 축으로 쪼갠 것인가. 사업부문이 없어 제품이나 지역으로 내려간 회사가
    # 있다(애플의 영업부문은 지역이다). 화면 제목이 이걸로 갈린다.
    if rec.get("axis") and rec["axis"] != "사업부문":
        out["ax"] = rec["axis"]
    # 총매출의 몇 %를 덮는지. 부문이 전부를 설명하지 않는 회사가 흔하다
    # (본사 몫·기타). 막대 높이를 총매출로 오해하지 않도록 적어둔다.
    # 100% 아래면 '부문이 매출 전부를 설명하지 않는다'(본사 몫·기타), 위면
    # '부문끼리 주고받은 것이 섞였다'는 뜻이다. 둘 다 적어야 막대 높이를
    # 총매출로 오해하지 않는다.
    if med is not None and (med < 0.95 or med > 1.05):
        out["cov"] = round(med * 100)
    return out


def ai_post_fill(packed, rec, fin_rec):
    """**화면에서 빈 분기에 AI 값을 넣는다**(11/05). AI 메우기는 원자료 기준 빈칸만 채웠다 — 원자료에는 칸이 있지만 틀려서(두 배로
    쌓였거나 한 부문뿐이라) 화면 직전에 지워진 분기는 AI 가 원문에서 맞게 읽어 놓고도 못 들어갔다(AI 7,833분기 중 2,478칸만 쓰임).
    화면 그림의 첫·끝 분기 사이에서 빈 분기만, AI 줄의 이름이 화면 이름과 90% 넘게(값 기준) 짝지어질 때만 넣는다."""
    if not packed or not rec or not rec.get("pts"):
        return 0
    al = seg_align(rec["pts"], fin_rec)
    names = packed["names"]
    idx = {n: i for i, n in enumerate(names)}
    have = {r[0] for r in packed["pts"] if any(v is not None for v in r[1:])}
    keys = sorted(lab_key(l) for l in have if lab_key(l) != (0, 0))
    if len(keys) < 2:
        return 0
    lo, hi = keys[0], keys[-1]
    # 이름 짝: 한글 표기가 같으면 그것, 아니면 **겹치는 분기의 값**으로(일본어 'パワーデバイス' 와 화면의 'Power Device' 처럼
    # 소스마다 표기가 다르다) — 겹치는 분기에서 1.5% 안으로 맞고 5% 넘게 어긋나는 분기가 없는 화면 줄이 하나뿐일 때.
    byl = {r[0]: r for r in packed["pts"]}
    amap = {}
    for ai, an in enumerate(rec["names"]):
        j = idx.get(seg_ko(an))
        if j is not None:
            amap[ai] = j
            continue
        cand = {}
        for r, (lab, _rev) in zip(rec["pts"], al):
            pr = byl.get(lab)
            v = r[ai + 1] if ai + 1 < len(r) else None
            if not pr or not v:
                continue
            for jj in range(len(names)):
                pv = pr[jj + 1] if jj + 1 < len(pr) else None
                if pv:
                    d = abs(v / pv - 1)
                    c = cand.setdefault(jj, [0, 0])
                    c[0] += d <= 0.015
                    c[1] += d > 0.05
        ok = [jj for jj, (g, b_) in cand.items() if g >= 1 and not b_]
        if len(ok) == 1 and ok[0] not in amap.values():
            amap[ai] = ok[0]
    add = []
    for r, (lab, _rev) in zip(rec["pts"], al):
        if not lab or lab in have or not (lo < lab_key(lab) < hi):
            continue
        row = [lab] + [None] * len(names)
        tot = got = 0
        for ai, v in enumerate(r[1:]):
            if not v:
                continue
            tot += abs(v)
            j = amap.get(ai)
            if j is not None and row[j + 1] is None:
                row[j + 1] = int(v)
                got += abs(v)
        if tot and got >= 0.9 * tot and sum(1 for v in row[1:] if v) >= 2:
            add.append(row)
            have.add(lab)
    if add:
        packed["pts"] = sorted(packed["pts"] + add, key=lambda x: lab_key(x[0]))
        AI_POST[0] += len(add)
        AI_POST[1] += 1
    return len(add)


def pack_ord(rec, fin_rec, kind=None):
    """수주 지표 -> {"names", "pts": [[분기 이름, 값…]], "ax": "수주"}. 이름은 실적 차트 것을 빌린다(seg_align).
    시점값(잔고)·흐름값(수주고)이 섞이므로 총매출과 대 보지 않는다. 1Q18 앞은 YoY 계산용으로만 남긴다."""
    pts = [r for r in rec.get("pts") or [] if re.match(r"\d{4}-\d\d-\d\d$", str(r[0]))]
    if len(pts) < 2:
        return None
    lab = seg_align(pts, fin_rec)
    if kind == "H":       # 반을 갈라 만든 가짜 분기 회사(홍콩)는 seg_align 이 접기 전 이름(2Q25)을 준다
        lab = [(l if (l or "")[1:2] == "H" else h_label(r[0]), v) for r, (l, v) in zip(pts, lab)]
    lab = [l for l, _rev in lab]
    if sum(bool(re.match(r"\d[QH]", str(l))) for l in lab) >= 3:
        # 매출이 연간뿐인 회사는 실적 차트 이름이 「2025」 다(가네마쓰엔지니어링 6402) — 수주는 분기 값이니 분기 이름을 단다
        lab = [q_label(r[0]) if re.fullmatch(r"20\d\d", str(l)) else l for r, l in zip(pts, lab)]
    rows, seen = [], set()
    for r, l in zip(pts, lab):
        if l in seen:
            continue
        seen.add(l)
        rows.append([l] + [int(v) if v else None for v in r[1:]])
    rows.sort(key=lambda r: lab_key(r[0]))
    rows = rows[-SEG_KEEP - 4:]
    if len(rows) < 2:
        return None
    return {"names": list(rec["names"]), "pts": rows, "ax": "수주"}


def load_monthly_web():
    """일본 월매출 — **流通ニュース 월차 기사**에서 온 것(`scrape_mon_web.py`).

    TDnet 첨부 PDF 와 **다른 우주를 메운다.** 월매출을 적시공시로 내는 회사는
    209곳인데, 니토리·패스트리·시마무라·젠쇼·요시노야·세븐&아이·야마다처럼
    **자사 IR 페이지에만 올리는 큰 회사**는 그 목록에 아예 없다(실측한 큰
    소매·외식 33곳 중 23곳). 값은 전년동월비(%)뿐이고 금액은 오지 않는다.
    """
    p = HERE / "data" / "monthly_web_jp.json"
    if not p.exists():
        return {}
    try:
        return (json.loads(p.read_text(encoding="utf-8")).get("codes") or {})
    except (ValueError, OSError) as e:
        print(f"  ! monthly_web_jp.json 읽기 실패: {e}")
        return {}


def load_monthly_ir():
    """회사 공식 월차 페이지 메타 + 읽힌 숫자.

    **parser 성공 여부와 공식 링크 존재 여부는 별개다.** 숫자를 못 읽었더라도
    sites 에 공식 月次 페이지를 찾았다면 그 링크를 기사보다 우선해야 한다.
    """
    p = HERE / "data" / "monthly_ir_jp.json"
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  ! monthly_ir_jp.json 읽기 실패: {e}")
        return {}
    out = {k: dict(v or {}) for k, v in (raw.get("codes") or {}).items()}
    for code, site in (raw.get("sites") or {}).items():
        if not site.get("page"):
            continue
        rec = out.setdefault(code, {})
        rec.setdefault("page", site.get("page", ""))
        if site.get("updated"):
            rec.setdefault("updated", site["updated"])
    return out


MON_STALE_GAP = 3          # 달


def mon_stale_codes():
    """**마지막 달이 석 달 넘게 뒤처진 종목** — 화면에 안 낸다.

    회원님이 ABC마트(2670) 카드를 짚으셨다. 2024년 11월 값 하나가 카드 맨 위에
    「+14.7% · 2024.11 YoY」로 크게 걸려 있고 그 뒤 스물두 달이 통째로 비어
    있었다 — "이런건 뭐야? 왜 옛날 데이터 일부만 읽혀있고. 이럴거면 하지마 그냥."
    옳은 지적이다. **낡은 값을 최신인 양 내놓는 것은 빈 카드보다 나쁘다** —
    나스닥 추정일을 캐시로 굳히면 안 된다는 것과 같은 규칙이다(틀린 날짜는 빈
    날짜보다 나쁘다).

    잣대는 **다른 회사들이 어디까지 냈는가**다(오늘 날짜가 아니라). 대부분은
    한두 달 전까지 내므로, 거기서 석 달 넘게 뒤처졌으면 그 회사는 우리 쪽에서
    끊긴 것이다 — 실측하면 99종목 중 89종목이 1~2달 전이고 10종목만 여기 걸린다
    (그중 다섯은 스물두 달 전에서 멈췄다: 스시로·ABC마트·세리아·쿠라스시·
    유니메이트. 전부 流通ニュース 가 2024년 말에 다루기를 그만둔 회사다).

    **자료는 그대로 쌓아 둔다.** 다시 실리기 시작하면 저절로 살아난다.
    """
    return _stale_from(_mon_last_months())


def _mon_key(p):
    return int(p[:4]) * 12 + int(p[5:7])


def _mon_last_months():
    """종목마다 **우리가 가진 마지막 달**. 두 소스를 합쳐서 본다."""
    last = {}
    try:
        got = json.loads((HERE / "data" / "monthly_nums_jp.json")
                         .read_text(encoding="utf-8"))
        for code, rec in (got.get("codes") or {}).items():
            ms = rec.get("months") or {}
            if ms:
                last[code] = max(last.get(code, ""), max(ms))
    except (ValueError, OSError):
        pass
    for src in (load_monthly_web(), load_monthly_ir()):
        for code, rec in src.items():
            ms = dict(rec.get("months") or {})
            ms.update(rec.get("pdf") or {})
            if ms:
                last[code] = max(last.get(code, ""), max(ms))
    return last


def _stale_from(last):
    if not last:
        return set()
    newest = _mon_key(max(last.values()))
    return {c for c, p in last.items() if newest - _mon_key(p) >= MON_STALE_GAP}


MONTHLY_SALES_TITLE = re.compile(
    r"売上|営業収益|営業収入|取扱高|販売高|月次業績|月商|"
    r"営業速報|営業概況|営業情報|販売状況|前年比速報|前年比データ|月次営業", re.I)
MONTHLY_NONSALES_TITLE = re.compile(
    r"在籍|技術者|稼働|契約件数|口座|運用実績|運営実績|運用資産|客室|ADR|RevPAR|"
    r"会員数|人員|KPI|輸送|乗車|旅客|発電|ポートフォリオ|ビットコイン|"
    r"イーサリアム|ETF|売買実績|受注|店舗数|取引台数|ホテル|経営パラメータ|保有", re.I)
# 「月次概況」「月次情報」처럼 무엇의 숫자인지 제목이 말하지 않는 꼴. 이런 제목은
# 첨부에서 **매출로 읽힌 수치가 있을 때만** 월매출로 친다(오검출이 놓침보다 나쁘다).
MONTHLY_GENERIC_TITLE = re.compile(r"月次|月度|前年比", re.I)
MONTHLY_SALES_METRIC = re.compile(r"売上|営業収益|営業収入|월매출|영업수입|全店|既存店", re.I)
_MON_SALES_NUMS = None


def _mon_sales_nums():
    """첨부 PDF 에서 매출 계열 수치가 읽힌 종목 코드."""
    global _MON_SALES_NUMS
    if _MON_SALES_NUMS is None:
        _MON_SALES_NUMS = set()
        try:
            codes = json.loads((HERE / "data" / "monthly_nums_jp.json")
                               .read_text(encoding="utf-8")).get("codes", {})
        except (ValueError, OSError):
            codes = {}
        for c, v in codes.items():
            ms = (v or {}).get("months") or {}
            if any(MONTHLY_SALES_METRIC.search(str(m.get("metric") or ""))
                   for m in ms.values()):
                _MON_SALES_NUMS.add(c)
    return _MON_SALES_NUMS


def _monthly_sales_td(r):
    """TDnet 月次 중 **월매출/매출성 지표**만 남긴다.

    '매달 내는 KPI' 전체와 '월매출'은 다르다. 가동률·기술자수·REIT 운용실적을
    월매출 화면에 섞지 않는다. 다만 제목에 「売上」이 박혀 있으면 KPI 가 같이
    적혀 있어도(「月次売上高及び…会員数」) 월매출이다.
    """
    title = str(r.get("title") or "")
    has_sales = "売上" in title
    if MONTHLY_NONSALES_TITLE.search(title) and not has_sales:
        return False
    if MONTHLY_SALES_TITLE.search(title):
        return True
    return bool(MONTHLY_GENERIC_TITLE.search(title)
                and str(r.get("code") or "") in _mon_sales_nums())


# 월매출 화면에서만 따로 부르는 이름 — 가게 이름이 회사 이름보다 익숙한 곳, 실적 캘린더에 없는 곳
MON_NAMES = {"7453": "무인양품", "7532": "돈키호테", "3563": "스시로", "7630": "코코이치", "3382": "세븐앤아이",
             "9147": "닛폰익스프레스", "7616": "콜로와이드", "8029": "룩홀딩스", "7606": "유나이티드애로즈"}


def monthly_names(monthly, packed):
    """월매출 목록의 한글 이름을 실적 캘린더 이름으로 맞춘다(기계 번역 이름 「물어코포」 「토라스코중산」 이 섞여 있었다)."""
    ko = {r[1]: r[2] for r in packed if r[9] == "jp" and r[2]}
    n = 0
    for r in monthly:
        name = MON_NAMES.get(r[2]) or re.sub(r"\s*(홀딩스|HD)$", "", re.sub(r"\(구 .*?\)$", "", ko.get(r[2]) or "")).strip()
        if len(name) >= 2 and name != r[3] and not (ko.get(r[2]) == r[3]):
            r[3] = name
            n += 1
    print(f"  월매출 회사 이름: 실적 캘린더와 맞춘 줄 {n}")
    return monthly


def load_monthly(packed):
    """일본 월매출을 **회사당 최신 1건**으로 정규화한다.

    핵심 원칙:
    - 발표일은 **공식 소스에서 확인된 날짜만** 쓴다.
    - 流通ニュース 의 기사 게시일은 발표일로 쓰지 않는다.
    - 대상월/발표일/원문 링크는 같은 소스 묶음에서 가져온다.
    - 공식 날짜가 없으면 빈칸으로 둔다. 틀린 날짜보다 빈 날짜가 낫다.

    row 뒤 두 칸:
      [11] 날짜 품질: official / unknown
      [12] 보조 기사일(공식 발표일이 아닐 때만 참고)
    """
    p = HERE / "data" / "monthly_jp.json"
    try:
        td_rows = (json.loads(p.read_text(encoding="utf-8")).get("rows", [])
                   if p.exists() else [])
    except (ValueError, OSError) as e:
        print(f"  ! monthly_jp.json 읽기 실패: {e}")
        td_rows = []
    td_all = td_rows
    td_rows = [r for r in td_rows if _monthly_sales_td(r)]

    web = load_monthly_web()
    ir = load_monthly_ir()
    # **이미 회사 IR·기사로 화면에 실리는 회사**는 제목이 KPI 꼴이라 걸러진 TDnet 공시도 다시 넣는다 — 그 공시의 첨부에서 바로 그 달이
    # 읽혔을 때만(12/15 핏이지 212A: 제목 「主要KPI（会員数…）」 이라 TDnet 줄이 빠지고, 같은 공시를 옮긴 회사 IR 사본은 예전 규칙으로
    # 10월까지만 읽혀 11월 141.7 을 읽어 놓고도 화면은 10월에 머물렀다).
    try:
        _nums = json.loads((HERE / "data" / "monthly_nums_jp.json").read_text(encoding="utf-8")).get("codes", {})
    except (ValueError, OSError):
        _nums = {}
    _kept = {id(r) for r in td_rows}
    for r in td_all:
        code = str(r.get("code") or "")
        if id(r) in _kept or not (code in ir or code in web):
            continue
        v = ((_nums.get(code) or {}).get("months") or {}).get(str(r.get("period") or ""))
        if v and r.get("doc") and v.get("doc") == r.get("doc"):
            td_rows.append(r)

    known, sect = {}, {}
    for q in packed:
        if q[9] == "jp":
            known.setdefault(q[1], q[2])
            if q[5]:
                sect.setdefault(q[1], q[5])

    td_by = {}
    for r in td_rows:
        code = str(r.get("code") or "")
        if code:
            td_by.setdefault(code, []).append(r)

    codes = sorted(set(td_by) | set(web) | set(ir))
    out = []

    for code in codes:
        tds = td_by.get(code) or []
        wr = web.get(code) or {}
        irr = ir.get(code) or {}

        periods = []
        periods += [str(r.get("period") or "") for r in tds if r.get("period")]
        periods += list((wr.get("months") or {}).keys())
        periods += list((irr.get("months") or {}).keys())
        periods += list((irr.get("pdf") or {}).keys())
        periods = [x for x in periods if re.match(r"^20\d{2}-\d{2}$", x)]
        if not periods:
            continue
        per = max(periods)

        td_hit = [r for r in tds if r.get("period") == per and r.get("date")]
        iv = ((irr.get("pdf") or {}).get(per)
              or (irr.get("months") or {}).get(per) or {})
        wv = (wr.get("months") or {}).get(per) or {}

        # **공식 날짜만 발표일 후보**다.
        official_dates = [r["date"] for r in td_hit if r.get("date")]
        # 회사 IR의 updated 는 페이지에 실제로 적힌 최종 업데이트일이다.
        # 그 페이지에 최신 대상월(per)이 실제 존재할 때만 쓴다.
        if iv and irr.get("updated"):
            official_dates.append(irr["updated"])
        release = min(official_dates) if official_dates else ""
        date_quality = "official" if release else "unknown"
        article_day = wv.get("day", "") if not release else ""

        # 원문은 **회사 공식 IR/PDF > TDnet > 기사**.
        source_kind, source_url = "", ""
        if iv and irr.get("page"):
            source_kind = "공식 IR"
            source_url = iv.get("doc") or irr.get("page")
        elif td_hit:
            best = sorted(td_hit, key=lambda r: (r.get("date", ""), r.get("time", "")))[-1]
            source_kind, source_url = "TDnet", best.get("doc", "")
        elif wv.get("doc"):
            source_kind, source_url = "기사", wv["doc"]

        raw_name = ""
        if td_hit:
            raw_name = td_hit[-1].get("name", "")
        raw_name = raw_name or irr.get("name", "") or wr.get("name", "")
        ko = known.get(code) or NAMES_AI.get("jp:" + code, ("",))[0]      # 달력에 없는 회사도 한국에서 부르는 이름으로(전곡→다야, 후라인구가든→플라잉가든)
        if not ko:
            ko, _lvl = to_korean(raw_name,
                                 companies.NOTABLE.get(code, ("",))[0])

        out.append([release, "", code, ko, raw_name, per, 1,
                    source_kind, source_url,
                    CAPS.get("jp:" + code, 0), sect.get(code, ""),
                    date_quality, article_day])

    return out

def _base_of(lab: str) -> str:
    """이름표에서 **기준 한 낱말만** 뽑는다(기존점/전점).

    카드에는 「103」 같은 지수도 「전년동월비」라는 말도 안 쓴다 — 회원님이
    그렇게 정하셨다. 다만 같은 매출이라도 기존점 기준과 전점 기준은 뜻이
    달라서 그 한 낱말은 남긴다. 둘 다 아니면 아무것도 안 적는다.
    """
    if "既存店" in lab:
        return "기존점"
    if "全店" in lab or "チェーン全店" in lab:
        return "전점"
    return ""


def _back_fill(rows, same_base):
    """**전년 같은 달을 되짚는다.**

    첨부 표에는 달마다 금액과 전년동월비가 나란히 적혀 있다. 그러면
    `금액 ÷ (전년동월비/100)` 이 곧 회사가 그 표에 함께 적어 둔 **전년 같은
    달의 금액**이다 — 홍콩 부문에서 비중에 총매출을 곱해 금액을 만드는 것과
    같은 규칙이다(회사가 낸 두 값의 산술이지 지어낸 값이 아니다).

    이게 필요한 이유는 표가 회계연도치만 싣기 때문이다. 3월 결산 회사가
    8월분을 내면 표에 4~8월 다섯 칸뿐이라 전년과 견줄 칸이 없다. 되짚으면
    그 다섯 달의 전년 같은 달이 서서 한 해가 나란해진다.

    - **기준이 같을 때만 한다.** 금액이 全店인데 전년비가 既存店이면 몫이
      전년 금액이 아니다(`same_base`).
    - **이미 값이 있는 달은 건드리지 않는다.** 실제로 받은 값이 언제나 위다.
    - **한 번만 되짚는다.** 되짚은 달에는 전년비를 달지 않으므로 그 달에서
      또 되짚는 일이 없다(어림이 어림을 낳지 않게).
    """
    if not same_base:
        return rows, 0
    have = {r[0] for r in rows if r[1] is not None}
    add = {}
    for per, rev, yoy in rows:
        if rev is None or yoy is None or not 20 <= yoy <= 500:
            continue
        y, mo = int(per[:4]), int(per[5:7])
        prev = f"{y - 1:04d}-{mo:02d}"
        if prev in have or prev in add:
            continue
        add[prev] = round(rev * 100.0 / yoy)
    if not add:
        return rows, 0
    # 되짚은 달은 네 번째 자리에 1 을 달아 둔다 — 화면이 옅게 그리고
    # 짚어 보는 글에 「전년 수치에서 되짚음」이라 적는다.
    rows = rows + [[k, v, None, 1] for k, v in add.items()]
    rows.sort(key=lambda r: r[0])
    return rows, len(add)


def _ratio_rows(months):
    """{달: {same, all, yoy}} -> 월차 시계열.

    기존점/전점이 있으면 그중 더 긴 계열을 쓰고, 둘 다 없으면 일반 월매출
    전년동월비(yoy)를 쓴다.
    """
    n_same = sum(1 for v in months.values() if v.get("same") is not None)
    n_all = sum(1 for v in months.values() if v.get("all") is not None)
    n_yoy = sum(1 for v in months.values() if v.get("yoy") is not None)
    if n_same or n_all:
        key = "same" if n_same >= n_all else "all"
        rows = [[p, None, v[key]] for p, v in sorted(months.items())
                if v.get(key) is not None]
        return rows, ("기존점" if key == "same" else "전점")
    if n_yoy:
        rows = [[p, None, v["yoy"]] for p, v in sorted(months.items())
                if v.get("yoy") is not None]
        return rows, "월매출"
    return [], ""


def _series_overlap_agrees(a, b, tol=0.6):
    """두 YoY 시계열이 같은 기준인지 겹치는 달로 확인한다."""
    aa = {r[0]: r[2] for r in a if len(r) > 2 and r[2] is not None}
    bb = {r[0]: r[2] for r in b if len(r) > 2 and r[2] is not None}
    ov = sorted(set(aa) & set(bb))
    if not ov:
        return False
    return all(abs(aa[p] - bb[p]) <= tol for p in ov[-3:])


def _merge_series(a, b):
    """a(백필) 위에 b(최신/우선)를 덮어 월별 [period, rev, yoy]를 합친다."""
    got = {r[0]: list(r[:3]) for r in a}
    for r in b:
        cur = got.setdefault(r[0], [r[0], None, None])
        if r[1] is not None:
            cur[1] = r[1]
        if r[2] is not None:
            cur[2] = r[2]
    return [got[p] for p in sorted(got)]


def _recent_month_coverage(rows, end_period, n=24):
    """end_period까지 최근 n개월 중 실제 숫자가 몇 달 있는지."""
    if not rows:
        return 0
    end = _mon_key(end_period or rows[-1][0])
    return len({r[0] for r in rows
                if end - n + 1 <= _mon_key(r[0]) <= end})


def _ir_pick(rec):
    """회사 IR의 HTML 최신표와 PDF 백넘버를 **안전할 때 합쳐** 쓴다.

    전에는 둘 중 하나만 골라서 HTML이 최신 6개월, PDF가 과거 24개월인 회사도
    차트에는 6개월만 나왔다. 기준명이 같거나, 겹치는 달 YoY가 실제로 일치할 때만
    PDF로 과거를 채우고 HTML을 최신값으로 덮는다.
    """
    tbl = rec.get("months") or {}
    pdf = rec.get("pdf") or {}

    trows, tbase = _ratio_rows(tbl)
    prows = [[p, v.get("rev"), v.get("yoy")] for p, v in sorted(pdf.items())
             if v.get("rev") is not None or v.get("yoy") is not None]
    plab = "".join(v.get("metric", "") for v in pdf.values())
    pbase = _base_of(plab)

    tlast = trows[-1][0] if trows else ""
    plast = prows[-1][0] if prows else ""

    if trows and prows:
        same_basis = bool(tbase and pbase and tbase == pbase)
        agrees = _series_overlap_agrees(trows, prows)
        if same_basis or agrees:
            picked = dict(pdf)
            picked.update(tbl)  # 겹치는 달 meta는 HTML 쪽을 우선
            return _merge_series(prows, trows), (tbase or pbase), picked

    if prows and (plast > tlast or
                  (plast == tlast and any(r[1] is not None for r in prows))):
        return prows, pbase, pdf
    if trows:
        return trows, tbase, tbl
    if prows:
        return prows, pbase, pdf
    return [], "", {}

STRICT_METRIC = re.compile(r"売上|営業収益|営業収入|取扱高|販売高|月商|前年|昨対")
POPPLER_SINCE = "2026-10-13"    # scrape_mon_jp 가 poppler 로 바꾸며(11/22) 다시 읽은 최근 40일 공시의 시작
WIDE_METRIC = re.compile(r"全社|全店|既存店|月次|百万円|千円")


def _tdnet_series(rec, wide=False):
    """월매출 PDF 에서 읽은 줄 -> 화면 계열. 매출성 지표만(ADR·가동률·점포수 같은 것은 이 화면 숫자가 아니다).
    wide=True 면 「全社合計」「全店」「(百万円)」「月次」 이름표도 받는다 — **원래 계열이 아예 없는 회사에만** 쓴다(11/22: 이것을 몰라
    히라마쓰·요시쿠스·시키가쿠·엔진 등이 10월분을 읽어 놓고도 화면에 없었다). 원래 계열이 있는 회사에 섞으면 全店 과 既存店 이 한 선에
    섞여 손으로 대조해 둔 표와 어긋난다(진스 3046). **한국어 이름표 줄**(「월매출 전년비」 — 옛 해석기가 제목만 보고 읽는 마지막 길)은
    여기 넣지 않는다 — 고메효 2780 의 35~40%·베리테 9904 의 석 달 내리 120.1 이 거기서 나왔다. 그 줄은 `extend_kr_months` 가
    겹치는 달이 맞을 때 새 달을 잇는 데만 쓴다."""
    months = rec.get("months") or {}
    strict_labels = [str(v.get("metric") or "") for v in months.values() if STRICT_METRIC.search(str(v.get("metric") or ""))]
    kizon = sum("既存" in m for m in strict_labels) > len(strict_labels) / 2      # 원래 계열이 기존점 기준인가
    rows = []
    for k, v in sorted(months.items()):
        metric = str(v.get("metric") or "")
        # poppler 로 다시 읽은 최근 공시(POPPLER_SINCE 이후)의 줄은 넓은 이름표도 받는다 — 같은 길이 대조값과 2/2·3/3 맞았다
        # (리베로 9245 「(単位：百万円)」 10월 111.4%). 다만 기존점 계열에 全店 줄을 잇지는 않는다(진스 3046).
        # 이름표에 해가 박힌 줄(「全店Sep.2023-」 = 2년 전 대비)은 전년비가 아니다(진스 3046 120% — 대조값 105%).
        fresh = (str(v.get("day") or "") >= POPPLER_SINCE and WIDE_METRIC.search(metric) and not (kizon and "全店" in metric)
                 and not re.search(r"(19|20)\d\d", metric))
        if metric and not (STRICT_METRIC.search(metric) or (wide and WIDE_METRIC.search(metric)) or fresh):
            continue
        if v.get("yoy") is not None and v["yoy"] <= 0:          # 전년비 0 은 빈 칸을 읽은 것이다(아즈원 7476)
            v = {**v, "yoy": None}
        rows.append([k, v.get("rev"), v.get("yoy"), 0,
                     v.get("doc", ""), v.get("day", ""), metric])
    # **같은 전년비가 석 달 넘게 똑같이 이어지면 표의 한 칸을 되풀이해 읽은 것이다**(11/22 베리테 9904: 8·9·10월이 모두 120.1).
    run = 1
    for i in range(1, len(rows) + 1):
        if i < len(rows) and rows[i][2] is not None and rows[i][2] == rows[i - 1][2]:
            run += 1
            continue
        if run >= 3:
            for j in range(i - run, i):
                rows[j][2] = None
        run = 1
    rows = [r for r in rows if r[1] is not None or r[2] is not None]
    # **공시한 달과 그 뒤의 달은 버린다** — 아직 끝나지 않은 달이다. 표 끝의 딴 칸(누계·전년 같은 달)이 달로 읽힌 것(11/22 세리아·다이이치:
    # 11월 초 공시에서 '2026-11' 이 나왔다). 공시를 통째로 버리지는 않는다 — 나머지 달은 손으로 대조한 값과 9/9 맞았다.
    return [r for r in rows if not (re.match(r"\d{4}-\d\d", str(r[5])) and r[0] >= str(r[5])[:7])]


def _tdnet_trusted(rows, target):
    """TDnet PDF 자동파싱 최신값을 화면에 내도 되는 최소 조건.

    자동 PDF parser 는 소수점/열 정렬 실패가 있을 수 있다. 같은 대상월이 있고,
    값 분포가 월매출 비율로 상식적인 범위에 있을 때만 최신 숫자를 '검증됨'으로
    취급한다. 통과 못 하면 원문은 남기되 숫자는 숨긴다.
    """
    hit = next((r for r in rows if r[0] == target), None)
    if not hit:
        return False
    yoy = hit[2]
    if yoy is None:
        return hit[1] is not None
    if not 40 <= yoy <= 220:
        return False
    ys = [r[2] for r in rows[-12:] if r[2] is not None]
    if ys and (sum(v < 30 or v > 250 for v in ys) >= max(2, len(ys) // 4)):
        return False
    return True


def _ir_series(rec):
    rows, base, picked = _ir_pick(rec)
    if not rows:
        return [], base
    out = []
    for r in rows:
        p, rev, yoy = r[:3]
        meta = picked.get(p) or {}
        out.append([p, rev, yoy, 0,
                    meta.get("doc") or rec.get("page", ""),
                    meta.get("day") or rec.get("updated", ""),
                    meta.get("metric", "")])
    return out, base


def _web_series(rec):
    months = rec.get("months") or {}
    n_same = sum(1 for v in months.values() if v.get("same") is not None)
    n_all = sum(1 for v in months.values() if v.get("all") is not None)
    key = "same" if n_same >= n_all else "all"
    base = "기존점" if key == "same" else "전점"
    rows = []
    for p, v in sorted(months.items()):
        if v.get(key) is None:
            continue
        rows.append([p, None, v[key], 0, v.get("doc", ""), v.get("day", ""), base])
    return rows, base


def ov_all():
    """자동으로 모은 회사(monthly_ov_jp.json) + 사이트가 자동 접속을 막아 손으로 옮긴 회사(monthly_ov_hand.json). 겹치면 자동 쪽 —
    같은 회사가 둘 다 있으면 줄(id)끼리 합치고, 손 쪽은 자동이 비운 달만 채운다."""
    out = {}
    for f in ("monthly_ov_jp.json", "monthly_ov_hand.json"):
        try:
            got = json.loads((HERE / "data" / f).read_text(encoding="utf-8")).get("codes") or {}
        except (ValueError, OSError):
            print(f"  해외 월매출: {f} 를 못 읽었다")
            continue
        for code, rec in got.items():
            if code not in out:
                out[code] = {**rec, "series": [{**s, "m": dict(s.get("m") or {})} for s in rec.get("series") or []]}
                continue
            have = {s["id"]: s for s in out[code]["series"]}
            for s in rec.get("series") or []:
                if s["id"] in have:
                    for p, v in (s.get("m") or {}).items():
                        have[s["id"]]["m"].setdefault(p, v)
                else:
                    out[code]["series"].append({**s, "m": dict(s.get("m") or {})})
    return out


def load_monthly_ov(codes):
    """해외 매출을 따로 내는 회사의 해외·국내 전년동월비(scrape_mon_ov.py). 월매출 목록에 있는 회사와 ext 표시한 회사(자동차처럼 대수를 내는 곳)만 싣는다.
    {코드: [{id, a 지역, k ov|home, b 기준, u 통화, r 줄세우기 대표, m [[YYYY-MM, 금액, 전년비 지수]…], doc}]}
    대표 줄: 해외 합계가 있으면 그것 하나, 없으면 지역마다 하나. 전점·기존점을 둘 다 내면 전점."""
    out = {}
    for code, rec in ov_all().items():
        ss = [s for s in rec.get("series") or [] if s.get("m")]
        if (code not in codes and not rec.get("ext")) or not any(s["side"] == "ov" for s in ss):
            continue
        total, seen, rows = any(s["area"] == "해외 합계" for s in ss), set(), []
        for s in ss:
            if s["side"] == "all":
                continue
            rep = s["side"] == "ov" and s["area"] not in seen and (not total or s["area"] == "해외 합계")
            if rep:
                seen.add(s["area"])
            rows.append({"id": s["id"], "a": s["area"], "k": s["side"], "b": s["base"], "u": s["cur"], "r": int(rep),
                         "m": [[p, v[1], v[0]] for p, v in sorted(s["m"].items())], "doc": rec.get("page") or s.get("doc") or ""})
        out[code] = rows
    return out


# 월매출 본 카드와 같은 계열인 줄 — 본 카드가 멈추거나(도쿄베이스·룩: 2026-09) 단위를 천 배 작게 읽은 곳(피플: 천엔을 엔으로)
OV_MAIN = {"3415": "all", "7865": "all", "8029": "home"}


def extend_ov_months(monthly_nums):
    """scrape_mon_ov 가 회사 자료에서 바로 읽은 값으로 본 카드를 잇는다. 겹치는 달이 대체로 같은 때만(계열이 다르면 손대지 않는다)."""
    try:
        got = json.loads((HERE / "data" / "monthly_ov_jp.json").read_text(encoding="utf-8")).get("codes") or {}
    except (ValueError, OSError):
        return monthly_nums
    n_new = 0
    for code, sid in OV_MAIN.items():
        n = monthly_nums.get(code)
        s = next((s for s in (got.get(code) or {}).get("series") or [] if s["id"] == sid), None)
        if not n or not s or not s.get("m"):
            continue
        have = {r[0]: r for r in n.get("m") or []}
        both = [p for p in s["m"] if p in have and have[p][2] is not None and s["m"][p][0] is not None]
        if len(both) < 6 or sum(abs(have[p][2] - s["m"][p][0]) <= 1 for p in both) < len(both) * .8:
            print(f"  월매출 {code}: 해외 자료의 같은 계열과 값이 안 맞아 잇지 않음({len(both)}달)")
            continue
        for p, (yoy, amt, _day) in s["m"].items():
            old = have.get(p)
            if old is None:
                n_new += 1
            have[p] = [p, amt if amt is not None else old and old[1], yoy if yoy is not None else old and old[2], 0]
        n["m"] = [have[p] for p in sorted(have)]
        last = n["m"][-1]
        if n.get("latest") and n["latest"].get("period") == last[0] and last[1] is not None and n["latest"].get("rev") is not None:
            n["latest"]["rev"] = last[1]
        n["verified"] = n["historyVerified"] = True
        if s.get("doc"):
            n["doc"] = s["doc"]
    print(f"  월매출 본 카드에 이은 달(해외 자료): {n_new}")
    return monthly_nums


def load_monthly_nums(monthly):
    """월매출 숫자를 source-aware 로 고른다.

    1) 최신 대상월과 **정확히 같은 달**을 가진 소스만 최신 숫자로 인정.
    2) 품질 우선순위: 회사 공식 IR > 기사 표 > TDnet PDF 자동파싱.
       TDnet 은 공식 문서지만 parser 오류 가능성이 있어 sanity check 를 통과해야
       최신 숫자를 화면에 낸다.
    3) 차트도 최신 대상월 이후의 잘못 읽힌 미래 달은 잘라낸다.
    """
    target = {r[2]: r[5] for r in monthly}
    meta = {r[2]: r for r in monthly}

    try:
        got = json.loads((HERE / "data" / "monthly_nums_jp.json")
                         .read_text(encoding="utf-8"))
    except (ValueError, OSError):
        got = {"codes": {}}

    # 3분 루프가 막 읽은 공시(monthly_nums_fresh_jp.json) — 본 파일보다 새 공시면 그 달을 이긴다
    try:
        fr, fresh_pp = {}, {}
        main_pp = got.get("pp")
        for fn in ("monthly_nums_fresh_jp.json", "monthly_rt_jp.json"):     # 3분 루프 PDF · 실시간 서버(공시 즉시, AI 포함)
            try:
                _j = json.loads((HERE / "data" / fn).read_text(encoding="utf-8"))
                for c, r in (_j.get("codes") or {}).items():
                    fresh_pp[c] = fresh_pp.get(c) or (_j.get("pp") == main_pp and fn == "monthly_nums_fresh_jp.json")
                    cur0 = fr.setdefault(c, {k: v for k, v in r.items() if k != "months"})
                    cur0.setdefault("months", {}).update({p_: v for p_, v in (r.get("months") or {}).items()
                                                          if p_ not in cur0.get("months", {}) or v.get("day", "") >= cur0["months"][p_].get("day", "")})
            except (ValueError, OSError):
                pass
        gc = got.setdefault("codes", {})
        for c, r in fr.items():
            cur = gc.setdefault(c, {k: v for k, v in r.items() if k != "months"})
            cm = cur.setdefault("months", {})
            for p_, v in (r.get("months") or {}).items():
                # 날짜가 같으면 **매출 이름표가 확실한 쪽**이 이긴다(11/22). 3분 루프의 한국어 이름표 줄이 본 파일의 poppler 값을 덮거나
                # (INGS 245A 114.8 → 123.5), 거꾸로 본 파일의 약한 줄이 3분 루프의 멀쩡한 값을 덮는 일(274A·3046·3415…)을 둘 다 막는다.
                sure = lambda x: bool(STRICT_METRIC.search(str((x or {}).get("metric") or "")))
                old_v = cm.get(p_)
                # 본 파일만 poppler 로 다시 읽었으면(pp) 같은 날 공시에서는 본 파일의 줄이 이긴다 — 한국어 이름표 줄(옛 해석기가 제목만 보고
                # 읽은 것)이 아닐 때만. 리베로 9245: 3분 루프의 옛 값 431% 가 본 파일 poppler 값 111.4% 를 덮었다.
                main_pop = (main_pp and not fresh_pp.get(c) and old_v is not None and old_v.get("day", "") == v.get("day", "")
                            and old_v.get("day", "") >= POPPLER_SINCE and not KR_METRIC.search(str(old_v.get("metric") or "")))
                if not main_pop and (old_v is None or v.get("day", "") > old_v.get("day", "")
                        or (v.get("day", "") == old_v.get("day", "") and (sure(v) or not sure(old_v)))):
                    cm[p_] = v
            for k in ("amount_label", "yoy_label"):
                if r.get(k) and not cur.get(k):
                    cur[k] = r[k]
    except (ValueError, OSError):
        pass
    ir_c, web_c = load_monthly_ir(), load_monthly_web()
    try:
        ai_c = {}
        for f in sorted((HERE / "data").glob("monthly_ai_jp*.json")):       # 갈래마다 제 파일(monthly_ai_jp_s0.json …)
            for c, r in (json.loads(f.read_text(encoding="utf-8")).get("codes") or {}).items():
                cur = ai_c.setdefault(c, {"name": r.get("name", ""), "months": {}, "yoy_label": r.get("yoy_label", ""),
                                          "amount_label": r.get("amount_label", "")})
                for p_, v in (r.get("months") or {}).items():
                    if p_ not in cur["months"] or v.get("day", "") > cur["months"][p_].get("day", ""):
                        cur["months"][p_] = v
    except (ValueError, OSError):
        ai_c = {}
    all_codes = set(target) | set((got.get("codes") or {})) | set(ir_c) | set(web_c) | set(ai_c)
    global NEWEST_MON
    ms = [k for src in ((got.get("codes") or {}), ir_c, web_c, ai_c) for rec in src.values() if isinstance(rec, dict)
          for part in ("months", "pdf") for k in (rec.get(part) or {}) if re.fullmatch(r"20\d\d-\d\d", str(k))]
    ms = [m for m in ms if m <= date.today().isoformat()[:7]]
    NEWEST_MON = _mon_key(max(ms)) if ms else 0
    out = {}

    for code in sorted(all_codes):
        want = target.get(code, "")
        cand = []

        rec = ir_c.get(code)
        if rec:
            rows, base = _ir_series(rec)
            if rows:
                cand.append((0, "회사 IR", rows, base, True, rec))

        rec = web_c.get(code)
        if rec:
            rows, base = _web_series(rec)
            if rows:
                cand.append((1, "기사 수치", rows, base, True, rec))

        rec = (got.get("codes") or {}).get(code)
        if rec:
            rows = _tdnet_series(rec) or _tdnet_series(rec, wide=True)
            if rows:
                base = _base_of(rec.get("amount_label", "") +
                                rec.get("yoy_label", ""))
                cand.append((2, "TDnet PDF", rows, base,
                             _tdnet_trusted(rows, want), rec))

        rec = ai_c.get(code)                                   # 표 규칙이 못 읽은 PDF 를 AI 가 읽고 원문 숫자로 검산한 것(ai_mon.py)
        if rec:
            rows = _tdnet_series(rec)
            if rows:
                cand.append((3, "AI 판독", rows, _base_of(rec.get("amount_label", "") + rec.get("yoy_label", "")),
                             _tdnet_trusted(rows, want), rec))

        # **낡은 소스는 버린다**(11/04 H2O 리테일링: IR 페이지의 2020~21년 PDF 만 읽혀 「최근 24개월」 카드에 2021년 3월이 최신으로 섰다).
        # 잣대는 오늘이 아니라 **모든 회사·소스 가운데 가장 새 달** — 거기서 석 달 넘게 뒤처진 계열은 그 회사의 지금을 말하지 않는다.
        cand = [c for c in cand if c[2] and _mon_key(max(r[0] for r in c[2])) >= NEWEST_MON - 3]
        if not cand:
            continue

        # 최신 공식 대상월보다 뒤의 자동 오독 달은 절대 차트에 싣지 않는다.
        norm = []
        for rank, src, rows, base, trusted, rawrec in cand:
            clipped = [r for r in rows if not want or r[0] <= want]
            if clipped:
                norm.append((rank, src, clipped, base, trusted, rawrec))
        if not norm:
            continue

        # 최신 스냅샷은 **공식성 우선**: IR > 기사 > TDnet parser.
        # 반면 24개월 차트는 **같은 최신월까지 도달한 신뢰 소스 중 가장 촘촘한
        # 시계열**을 고른다. 예: PPIH는 공식 IR 표가 1개월뿐이어도 기사 쪽에는
        # 20개월+가 이미 쌓여 있다. 최신 숫자는 공식 IR을 쓰되 차트 과거를
        # 1개월로 잘라 버리면 '데이터 없음'처럼 보이는 문제가 생긴다.
        exact = [x for x in norm if want and any(r[0] == want for r in x[2])]
        pool = exact or norm
        pool.sort(key=lambda x: x[0])
        rank, src, rows, base, trusted, rawrec = pool[0]

        latest = next((r for r in reversed(rows) if not want or r[0] == want),
                      rows[-1])
        latest_doc = latest[4] if len(latest) > 4 else ""

        # 차트용 history는 최신월 도달 여부 → 최근 24개월 커버리지 → 소스 품질 순.
        # 그리고 기준(기존점/전점)이 같거나 겹치는 달 숫자가 실제로 일치할 때만
        # 다른 소스의 과거를 이어 붙인다. 기준이 다른 계열을 억지로 한 선으로
        # 연결하지 않는다.
        hist_choices = [x for x in (exact or norm) if x[4]] or (exact or norm)
        hist_choices.sort(
            key=lambda x: (-_recent_month_coverage(x[2], want), x[0]))
        hrank, hsrc, hrows, hbase, htrusted, hrawrec = hist_choices[0]
        history_rows = list(hrows)
        history_base = hbase
        history_srcs = [hsrc]
        for orank, osrc, orows, obase, otrusted, _oraw in sorted(
                norm,
                key=lambda x: (-_recent_month_coverage(x[2], want), x[0])):
            if osrc == hsrc or not otrusted:
                continue
            same_basis = bool(history_base and obase and history_base == obase)
            agrees = _series_overlap_agrees(history_rows, orows)
            if not (same_basis or agrees):
                continue
            # history_rows(주계열)가 겹치는 달에서는 우선한다.
            history_rows = _merge_series(orows, history_rows)
            if not history_base:
                history_base = obase
            history_srcs.append(osrc)

        # TDnet 은 리스트 원문과 같은 PDF일 때만 최신값을 검증 처리.
        if src == "TDnet PDF" and code in meta:
            list_doc = meta[code][8]
            if list_doc and latest_doc and list_doc != latest_doc:
                trusted = False

        snap = {"period": latest[0]}
        if latest[1] is not None:
            snap["rev"] = latest[1]
        if latest[2] is not None:
            snap["yoy"] = latest[2]
        if base:
            snap["base"] = base

        # 최신월에 전점/기존점이 둘 다 있는 소스라면 둘 다 화면에 보여준다.
        # 차트는 한 기준만 쓰더라도 최신 스냅샷까지 하나로 뭉개지 않는다.
        if src == "회사 IR":
            mv = (rawrec.get("months") or {}).get(latest[0]) or {}
            if mv.get("same") is not None:
                snap["same"] = mv["same"]
            if mv.get("all") is not None:
                snap["all"] = mv["all"]
            if mv.get("yoy") is not None:
                snap["yoy"] = mv["yoy"]
            pv = (rawrec.get("pdf") or {}).get(latest[0]) or {}
            if snap.get("rev") is None and pv.get("rev") is not None:
                snap["rev"] = pv["rev"]
            if snap.get("yoy") is None and pv.get("yoy") is not None:
                snap["yoy"] = pv["yoy"]
        elif src == "기사 수치":
            mv = (rawrec.get("months") or {}).get(latest[0]) or {}
            if mv.get("same") is not None:
                snap["same"] = mv["same"]
            if mv.get("all") is not None:
                snap["all"] = mv["all"]

        out[code] = {
            "m": [r[:4] for r in history_rows],
            "src": src,
            "base": base,
            "historySrc": " + ".join(history_srcs),
            "historyBase": history_base,
            "verified": bool(trusted and (not want or latest[0] == want)),
            "historyVerified": bool(htrusted),
            "doc": latest_doc,
            "latest": snap,
        }

    return out

KR_METRIC = re.compile(r"매출|영업수입|전년")


def extend_kr_months(monthly, nums):
    """**한국어 이름표로 읽힌 줄은 새 달을 잇는 데만 쓴다**(11/22 회원님: "10월 월매출이 안 채워진 게 너무 많다").
    표 읽기의 한 갈래가 이름표를 「월매출 전년비」처럼 한국어로 적는데, 매출 낱말 거름이 일본어만 알아봐 이 줄이 통째로 빠졌다
    (59개사 1,392개월 · 10월분 29개사). 그대로 다 살리면 엉터리가 같이 들어온다 — 9904 는 4~10월이 전부 120.1 로 찍혔다.
    그래서 **화면 계열과 겹치는 달이 둘 이상이고 전부 0.15 안에서 같을 때만**, 그 계열의 마지막 달 **뒤의** 달(공시 목록의 대상 달까지)을
    잇는다. 있는 값은 덮지 않는다."""
    want = {r[2]: r[5] for r in monthly}
    kr = {}
    for fn in ("monthly_nums_jp.json", "monthly_nums_fresh_jp.json"):
        try:
            codes = json.loads((HERE / "data" / fn).read_text(encoding="utf-8")).get("codes") or {}
        except (OSError, ValueError):
            continue
        for c, r in codes.items():
            for p_, v in (r.get("months") or {}).items():
                day = str(v.get("day") or "")
                if (v.get("yoy") is None or not KR_METRIC.search(str(v.get("metric") or ""))
                        or (re.match(r"\d{4}-\d\d", day) and p_ >= day[:7])):
                    continue
                old = kr.setdefault(c, {}).get(p_)
                if not old or day >= old[1]:
                    kr[c][p_] = (v["yoy"], day, v.get("doc", ""))
    n_co = n_m = 0
    for c, ks in kr.items():
        rec, w = nums.get(c), want.get(c)
        if not rec or not rec.get("m") or not w:
            continue
        have = {r[0]: r[2] for r in rec["m"] if r[2] is not None}
        last = max(r[0] for r in rec["m"])
        if last >= w:
            continue
        ov = [p_ for p_ in ks if p_ in have]
        if len(ov) < 2 or any(abs(ks[p_][0] - have[p_]) > 0.15 for p_ in ov):
            continue
        add = sorted(p_ for p_ in ks if last < p_ <= w)
        if not add:
            continue
        rec["m"] = rec["m"] + [[p_, None, ks[p_][0], 0] for p_ in add]
        top = add[-1]
        rec["latest"] = {"period": top, "yoy": ks[top][0], **({"base": rec["latest"]["base"]} if (rec.get("latest") or {}).get("base") else {})}
        rec["doc"] = ks[top][2] or rec.get("doc", "")
        rec["historySrc"] = (rec.get("historySrc") or rec.get("src") or "") + " + TDnet PDF(새 달)"
        n_co += 1
        n_m += len(add)
    print(f"  월매출: 한국어 이름표 줄로 새 달을 이은 회사 {n_co} · {n_m}달")
    return nums


def apply_reviewed_monthly(monthly, nums):
    """Source-linked, same-metric backfill; collectors never overwrite this archive."""
    path = HERE / 'data' / 'monthly_reviewed_jp.json'
    if not path.exists():
        return monthly, nums
    board = json.loads(path.read_text(encoding='utf-8'))
    excluded = set(board.get('excludedCodes', []))
    rows = {r[2]: r for r in monthly if r[2] not in excluded}
    for code in excluded:
        nums.pop(code, None)
    labels = {'all': '전점', 'same': '기존점', 'yoy': '매출'}
    ir_records = load_monthly_ir()
    for company in board['companies']:
        code, metric = company['code'], company['defaultMetric']
        evidence = {}
        history = []
        observations = dict(company['months'])
        # Match the reviewed metric directly, before the automatic chart picks
        # its default (often same-store). A default choice must not freeze an
        # all-store reviewed series. Require three agreeing overlap months and
        # reject every conflict; reviewed observations always win.
        ir = ir_records.get(code, {})
        candidates = ir.get('months') or {}
        overlap = [(v[metric], observations[p][metric]['ratio'])
                   for p, v in candidates.items()
                   if isinstance(v.get(metric), (int, float))
                   and p in observations and metric in observations[p]]
        if len(overlap) >= 3 and all(abs(a - b) < 0.15 for a, b in overlap):
            last_reviewed = max(observations, default='')
            for period, values in candidates.items():
                ratio = values.get(metric)
                source = values.get('doc') or ir.get('page', '')
                if (period >= date.today().strftime('%Y-%m')
                        or metric in observations.get(period, {})
                        or not isinstance(ratio, (int, float)) or not source):
                    continue
                # Historical fills need the URL recorded when that month was
                # parsed, not a current-page fallback for old cached values.
                if period <= last_reviewed and not values.get('doc'):
                    continue
                observations[period] = dict(observations.get(period, {}))
                observations[period][metric] = {
                    'ratio': ratio, 'source': source, 'scope': company['scope'],
                    'kind': '공식 IR 자동 보충 · 기존 검증값 대조',
                    'checkedAt': ir.get('ts', '')}
        for period, values in sorted(observations.items()):
            item = values.get(metric, {})
            ratio = item.get('ratio')
            if not isinstance(ratio, (int, float)) or not item.get('source'):
                continue
            history.append([period, None, ratio, 0])
            evidence[period] = item
        if not history:
            continue
        # 대조표가 최근 2년에 몇 달 없는데 자동 수집이 훨씬 촘촘하면 대조표로 덮지 않는다(11/04 2311: 대조표 1달 · PDF 45달)
        recent = (date.today() - timedelta(days=730)).strftime('%Y-%m')
        old0 = nums.get(code, {})
        if (sum(1 for r in history if r[0] >= recent) < 6
                and sum(1 for r in old0.get('m', []) if r[0] >= recent and r[2] is not None) >= 12):
            continue
        base = labels[metric]
        # Only append later automatic observations when both scope and metric
        # match an explicitly reviewed series. Never replace reviewed history.
        old = nums.get(code, {})
        reviewed = {r[0]: r[2] for r in history}
        overlap = [r for r in old.get('m', []) if r[0] in reviewed and r[2] is not None]
        same_history = (len(overlap) >= 3 and
                        all(abs(r[2] - reviewed[r[0]]) < 0.15 for r in overlap))
        # **자동으로 모은 달로 빈 달을 메운다**(11/04 회원님 "일본 월매출 빈 곳이 너무 많다"). 예전엔 대조표가 있는 회사의 자동 수집분을
        # 대조표 끝 달 뒤로만 붙이고 그 앞은 통째로 버려서, PDF·AI 판독으로 채운 달이 대조표의 빈 달에 들어오지 못했다(134곳).
        # 겹치는 달이 맞거나(같은 계열) 기준이 같을 때 **빈 달만** 채운다 — 대조표 값은 절대 덮지 않는다.
        if (old.get('historyBase') == base or same_history) and (
                same_history or len(overlap) < 3 or old.get('scope') == company['scope']):
            history.extend(r for r in old.get('m', []) if r[0] not in evidence and r[2] is not None)
            history.sort(key=lambda r: r[0])
        latest = history[-1]
        item = evidence.get(latest[0], {})
        doc = item.get('source') or old.get('doc', '')
        prior = rows.get(code)
        official_date = prior[0] if prior and prior[5] == latest[0] and prior[11] == 'official' else ''
        rows[code] = [official_date, '', code, company['name'], company['originalName'],
                      latest[0], '', '월별 원자료', doc,
                      company.get('capKrw', 0) / USD_KRW / 1e9,
                      company.get('sector', '기타'), 'official' if official_date else 'unknown', '']
        nums[code] = {'m': history, 'src': '원자료 대조', 'base': base,
                      'scope': company['scope'], 'note': company.get('note', ''),
                      'historySrc': '월별 출처 보존 · 원자료 대조', 'historyBase': base,
                      'verified': True, 'historyVerified': True, 'doc': doc,
                      'evidence': evidence,
                      'latest': {'period': latest[0], 'yoy': latest[2], 'base': base}}
    return list(rows.values()), nums

def apply_series_match(monthly, nums):
    """**표의 전년비 줄 중 화면 이력과 같은 줄을 찾아 빈 달을 잇는다**(11/23 회원님: 월매출 큰 회사 빈칸 "근본적으로 고쳐").

    화면은 회사마다 정해 둔 계열(대조표 `monthly_reviewed_jp` 의 전점·기존점, 이온은 イオンリテール 全店)을 잇는데, 표 읽기는 표의
    **첫 전년비 줄** 하나만 냈다. 그 줄이 다른 계열이면(패스트리 既存店 ↔ 화면 直営店, 이온은 자회사 표) 새 달이 통째로 버려져
    큰 회사 137곳의 10월이 비었다. 지금 수집기(TDnet 첨부·회사 IR PDF)는 표의 전년비 줄을 **전부** `series` 로 남긴다. 여기서
    **이미 가진 이력과 석 달 넘게 겹치고 겹친 달이 전부 0.15 안에서 맞는 줄**만 골라 **빈 달만** 채운다 — 원장 메우기와 같은 잣대다.
    우연히 석 달이 0.15 안에서 맞을 일은 없으므로 엉뚱한 줄이 붙지 않는다. 있는 값은 덮지 않는다."""
    cur = (datetime.utcnow() + timedelta(hours=9)).strftime('%Y-%m')
    cands = {}
    for fn in ('monthly_nums_jp.json', 'monthly_nums_fresh_jp.json', 'monthly_ir_jp.json', 'monthly_web_jp.json'):
        try:
            codes = json.loads((HERE / 'data' / fn).read_text(encoding='utf-8')).get('codes') or {}
        except (OSError, ValueError):
            continue
        for code, rec in codes.items():
            # 회사 IR 표·流通ニュース 기사의 달별 값(same=기존점·all=전점·yoy)도 같은 잣대로 잇는다 — 시마무라(8227)는 기사에 10월 全店 104.4 가
            # 있었는데 화면 이력과 줄을 대 보지 않아 비어 있었다(11/23).
            for key in (('same', 'all', 'yoy') if fn in ('monthly_ir_jp.json', 'monthly_web_jp.json') else ()):
                mm = {p: v[key] for p, v in (rec.get('months') or {}).items() if isinstance(v, dict) and isinstance(v.get(key), (int, float))}
                if len(mm) >= 2:
                    d = cands.setdefault(code, {}).setdefault(f'{fn}:{key}', {})
                    for p, v in mm.items():
                        d[p] = [v, (rec['months'][p].get('doc') or rec.get('page') or ''), rec['months'][p].get('day') or '']
            for lab, mm in (rec.get('series') or {}).items():
                d = cands.setdefault(code, {}).setdefault(lab, {})
                for p, v in mm.items():
                    if isinstance(v, list) and isinstance(v[0], (int, float)) and (p not in d or (v[2] or '') >= (d[p][2] or '')):
                        d[p] = v
    filled = cos = 0
    for code, sers in cands.items():
        n = nums.get(code)
        if not n or not n.get('m'):
            continue
        hist = {r[0]: r[2] for r in n['m'] if r[2] is not None}
        have = {r[0] for r in n['m']}
        # 석 달 겹쳐 0.15 안 — 또는 두 달뿐이면 0.05 안에서 맞고 **그렇게 맞는 줄이 하나뿐일 때**(PPIH: 회계연도 첫 공시라 7·8월만 겹친다).
        ok = []
        for lab, mm in sers.items():
            if re.search(r'客数|客単価|店舗数|会員数|稼働|件数|人数|台数', lab):   # 매출이 아닌 줄(바로크 3548 의 客数 가 화면 이력과 우연히 맞았다)
                continue
            ov = [p for p in mm if p in hist]
            if len(ov) >= 3 and all(abs(mm[p][0] - hist[p]) < 0.15 for p in ov):
                ok.append((len(ov), lab))
            elif len(ov) == 2 and all(abs(mm[p][0] - hist[p]) <= 0.05 for p in ov):
                ok.append((2, lab))
        if not ok or (max(ok)[0] == 2 and len(ok) > 1):
            continue
        best = max(ok)[1]
        add = [(p, v) for p, v in sers[best].items() if p not in have and p < cur]
        if not add:
            continue
        ev = n.setdefault('evidence', {})
        for p, v in add:
            n['m'].append([p, None, v[0], 0])
            ev[p] = {'ratio': v[0], 'source': v[1], 'kind': '자동 수집 · 같은 계열 대조', 'scope': best}
        n['m'].sort(key=lambda r: r[0])
        last = n['m'][-1]
        if n.get('latest') and last[0] > n['latest'].get('period', ''):
            n['latest'] = {**n['latest'], 'period': last[0], 'yoy': last[2]}
        for r in monthly:
            if r[2] == code and (r[5] or '') < last[0]:
                r[5] = last[0]
        filled += len(add)
        cos += 1
    print(f"  월매출 같은 계열 잇기: {cos}곳 · {filled}달")
    return monthly, nums


def apply_ledger_fill(monthly, nums):
    """월차 원장(`data/monthly_ledger_jp.json`)으로 **빈 달만** 채운다.

    원장 값은 화면 기준(전점/기존점/매출)과 같은 계열이고, 이미 있는 값과 겹치는
    달이 전부 맞을 때만 파일에 실렸다(만드는 쪽에서 대조). 여기서는 있는 값을
    절대 덮지 않는다. 검증된 이력이 없던 회사만 원장 계열을 통째로 들인다.
    """
    path = HERE / 'data' / 'monthly_ledger_jp.json'
    if not path.exists():
        return monthly, nums
    board = json.loads(path.read_text(encoding='utf-8'))
    known = {r[2] for r in monthly}
    sect_ko = {'小売業': '소매업', 'サービス業': '서비스', '卸売業': '도매업',
               '陸運業': '육운업', '食料品': '식료품', '繊維製品': '섬유'}
    for code, c in board.get('companies', {}).items():
        if code not in known:
            # 원장에만 있는 회사(TDnet 제목이 월매출로 안 읽히거나 IR 에만 올리는 곳).
            ko, _ = to_korean(c.get('name', ''), companies.NOTABLE.get(code, ("",))[0])
            monthly.append(['', '', code, ko, c.get('name', ''), c.get('latestMonth', ''),
                            '', '월차 원장', c.get('source', ''), CAPS.get('jp:' + code, 0),
                            sect_ko.get(c.get('sector', ''), '기타'), 'unknown', ''])
            known.add(code)
        n = nums.get(code)
        col = c['series']
        if not n or not n.get('historyVerified'):
            base = '기존점' if '既存' in col else '전점' if '全店' in col else '매출'
            n = nums[code] = {'m': [], 'src': '월차 원장', 'base': base,
                              'scope': col.replace(' 전년比', '').replace(' (금액 환산)', ''),
                              'historySrc': '월차 원장 보충', 'historyBase': base,
                              'verified': True, 'historyVerified': True,
                              'doc': c.get('source', '')}
        have = {r[0] for r in n['m'] if r[2] is not None}
        n['m'] = [r for r in n['m'] if r[0] not in c['months'] or r[2] is not None]
        ev = n.setdefault('evidence', {})
        for p, ratio in c['months'].items():
            if p in have:
                continue
            n['m'].append([p, None, ratio, 0])
            ev[p] = {'ratio': ratio, 'source': c.get('source', ''),
                     'kind': '월차 원장 보충', 'scope': col}
        n['m'].sort(key=lambda r: r[0])
    return monthly, nums


def apply_monthly_old(nums):
    """2018년부터의 옛 달을 채운다(`data/monthly_old_jp.json`, 회원님 12/25 "18년부터").

    거래소 보관소의 옛 월차 공시를 읽은 값. 화면에 이미 있는 달과 겹쳐 같은 줄로 확인된 회사만 실렸다. 빈 달만 채운다.
    """
    path = HERE / 'data' / 'monthly_old_jp.json'
    if not path.exists():
        return nums
    add = 0
    for code, c in json.loads(path.read_text(encoding='utf-8'))['codes'].items():
        n = nums.get(code)
        if not n or not n.get('historyVerified'):
            continue
        have = {r[0] for r in n['m'] if r[2] is not None}
        n['m'] = [r for r in n['m'] if r[0] not in c['m'] or r[2] is not None]
        ev = n.setdefault('evidence', {})
        for p, ratio in c['m'].items():
            if p not in have:
                n['m'].append([p, None, ratio, 0])
                ev[p] = {'ratio': ratio, 'source': '옛 월차 공시(JPX 보관소)', 'kind': '옛 공시', 'scope': c.get('line', '')}
                add += 1
        n['m'].sort(key=lambda r: r[0])
    print(f"  일본 월매출: 2018년부터의 옛 달 {add}칸 채움")
    return nums


def apply_monthly_fix(monthly, nums):
    """수집기가 다른 줄(점포 수·손님 수)이나 작년 표를 읽은 회사를 원문과 대조한 값으로 바꾼다(`data/monthly_fix_jp.json`).

    그 뒤에 자동으로 붙는 새 달은 겹치는 최근 12달의 8할이 맞고, 전년 같은 달 값의 복사가 아닐 때만 잇는다.
    """
    path = HERE / 'data' / 'monthly_fix_jp.json'
    if not path.exists():
        return monthly, nums
    board = json.loads(path.read_text(encoding='utf-8'))
    hide = set(board.get('hide', {}))
    monthly = [r for r in monthly if r[2] not in hide]
    for code in hide:
        nums.pop(code, None)
    for code, c in board['companies'].items():
        old, good = nums.get(code) or {}, c['months']
        auto = {r[0]: r for r in old.get('m', []) if r[2] is not None}
        both = sorted(set(auto) & set(good))[-12:]
        hit = sum(abs(auto[p][2] - good[p]) < 1.05 for p in both)
        last = max(good)
        m = [[p, None, v, 0] for p, v in sorted(good.items())]
        if len(both) >= 6 and hit >= len(both) * 0.8:
            m = [auto[p] for p in sorted(auto) if p < min(good)] + m
            m += [auto[p] for p in sorted(auto) if p > last
                  and abs(auto[p][2] - good.get(f"{int(p[:4]) - 1}{p[4:]}", -999)) >= 0.05]
        nums[code] = {'m': m, 'src': '원문 대조', 'base': c['base'], 'scope': c['scope'], 'historySrc': '원문 대조',
                      'historyBase': c['base'], 'verified': True, 'historyVerified': True, 'doc': c['source'],
                      'evidence': {p: {'ratio': v, 'source': c['source'], 'kind': '원문 대조', 'scope': c['scope']} for p, v in good.items()},
                      'latest': {'period': m[-1][0], 'yoy': m[-1][2], 'base': c['base']}}
    print(f"  월매출: 원문 대조로 바꾼 회사 {len(board['companies'])}곳 · 확인 전까지 뺀 회사 {len(hide)}곳")
    return monthly, nums


def load_monthly_sector(nums):
    """일본 업황 차트의 업종 {코드: 업종}. 새로 월매출을 내기 시작한 회사는 파일에 넣기 전까지 빠지므로 이름을 찍는다."""
    path = HERE / "data" / "monthly_sector_jp.json"
    if not path.exists():
        return {}
    out = {c: t for t, cs in json.loads(path.read_text(encoding="utf-8"))["sect"].items() for c in cs}
    miss = [c for c, n in nums.items() if c not in out and n.get("historyVerified")]
    print(f"  일본 업황: 업종이 있는 회사 {len(out)}곳 · 업종이 없는 회사 {len(miss)}곳 {' '.join(miss[:30])}")
    return out


def _names_ai():
    """AI 가 받아 온 '한국에서 부르는 회사 이름'(ai_names.py → data/names_ko_ai*.json, 회원님 11/03 「송옥」 → 마쓰야).
    원문 이름이 그때와 같을 때만 쓴다."""
    out = {}
    for f in sorted((HERE / "data").glob("names_ko_ai*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            for k, v in d.get("ko", {}).items():
                out[k] = (v, d.get("src", {}).get(k, ""))
        except (OSError, ValueError):
            pass
    return out


NAMES_AI = _names_ai()

# 이름이 바뀐 회사(name_moves.py — 회원님 12/18 「베이진이 비원 메디슨으로 바뀌어 못 찾았다. 이름이 바뀌면 알아서, 한동안은 (구 옛 이름)도」)
import name_moves                                             # noqa: E402
NAME_MOVES = name_moves.load().get("moves", {})
NAME_MOVES_ON = name_moves.active()


def hand_ko(mkt, code, ko):
    """사람 사전(NOTABLE·NAMES) 이름이 **바뀌기 전 이름 그대로**면 버린다 — 사전을 고치기 전까지 옛 이름이 뜨면 안 된다."""
    m = NAME_MOVES.get(mkt + ":" + code)
    if ko and m and name_moves.base(ko) == m.get("old"):
        return ""
    return ko


def ai_ko(mkt, code, src):
    """AI 한글 이름 — 이름이 바뀐 회사는 새 원문에 대해 받은 것만 쓴다."""
    a = NAMES_AI.get(mkt + ":" + code)
    if not a:
        return ""
    m = NAME_MOVES.get(mkt + ":" + code)
    if m and a[1] and src and a[1] != src:
        return ""
    return a[0]


def tag_old_names(rows):
    """잡은 날부터 180일은 「새 이름(구 옛 이름)」. 검색도 옛 이름으로 찾힌다(이름 칸이 찾는 말에 들어간다)."""
    n = set()
    newest = {}
    for p in rows:                                     # 옛 이름으로 낸 지난 발표 줄도 새 이름으로 맞춘다(한 회사 두 이름 X)
        k = p[9] + ":" + p[1]
        if k in NAME_MOVES and (k not in newest or (p[0] or "9999") >= (newest[k][0] or "9999")):
            newest[k] = p
    for p in rows:
        k = p[9] + ":" + p[1]
        if k in newest and newest[k] is not p:
            p[2], p[7], p[8] = newest[k][2], newest[k][7], newest[k][8]
        m = NAME_MOVES_ON.get(k)
        old = (m or {}).get("old") or ""
        if not old or old in p[2] or name_moves.norm(old) == name_moves.norm(p[2]):
            continue
        p[2] = f"{p[2]}(구 {old})"
        n.add(k)
    return n


def pack_jp(r):
    """일본만 기계 변환을 거친다. 원본이 일본어라 그대로는 훑어보기가 안 된다."""
    hand = hand_ko("jp", r["code"], companies.NOTABLE.get(r["code"], ("",))[0])
    ko, lvl = to_korean(r["name"], hand)
    ai = ai_ko("jp", r["code"], r["name"])
    if ai and not hand and (lvl == 0 or not re.search(r"[가-힣]", ko)
                            or re.search(r"[぀-ヿ㐀-鿿]", ko)):
        ko, lvl = ai, 1                                  # 기계 변환(한자 한국음)보다 그 회사를 아는 쪽이 낫다
    return [r["date"], r["code"], ko,
            r.get("fy", "").replace("月期", "월 결산"),
            KIND_MAP.get(r.get("kind", ""), r.get("kind", "")),
            SECTOR_KO.get(r.get("sector", ""), r.get("sector", "")),
            MARKET_KO.get(r.get("market", ""), r.get("market", "")),
            r["name"], lvl, "jp", "", CAPS.get("jp:" + r["code"], 0)
            # TDnet 줄에는 실제 공시 시각이 있다. 닛케이·JPX 예정에는 없다.
            ] + list(to_kst("jp", r["date"], r.get("time", ""), "")
                     if r.get("time") or r["code"] not in JP_LAST_TIME
                     # 시각이 없는 예정은 **그 회사가 지난번 실제로 낸 시각**으로
                     # 어림한다. 일괄 15시는 15:30·16:00 에 내는 대형주를 다 틀렸다.
                     # 어림이므로 정확도는 0(「경」)이다.
                     else (r["date"], JP_LAST_TIME[r["code"]], 0))


# 홍콩 결산기는 원본이 공시 문서 제목이라 통째로 영어 한 문장이다.
#   'ANNOUNCEMENT OF THE RESULTS FOR THE THREE MONTHS ENDED 31 MARCH 2026'
# 그대로 실으면 칸을 넘겨 문장 중간에서 잘린다. 어느 기간인지만 뽑아 적는다.
# 표현이 회사마다 제각각이라(31 MARCH 2026 / MARCH 31, 2026 / 31ST MARCH ...)
# 몇 갈래로 나눠 본다. 그래도 못 읽으면 **원문을 그대로 둔다** — 짐작해 넣지 않는다.
HK_MONTH = {m: i + 1 for i, m in enumerate(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY",
     "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"])}
HK_SPAN = {"THREE": "분기", "SIX": "반기", "NINE": "누적 9개월", "TWELVE": "연간"}
HK_ORD = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4}
_MON = "|".join(HK_MONTH)
# '(기간) ENDED (날짜)' — 날짜는 '31 MARCH 2026' 과 'MARCH 31, 2026' 둘 다 온다.
HK_ENDED = re.compile(
    r"(?:(THREE|SIX|NINE|TWELVE)\s+MONTHS|(?:HALF-YEAR\s+)?(YEAR|PERIOD))\s+ENDED\s+"
    r"(?:\d{1,2}(?:ST|ND|RD|TH)?\s+(" + _MON + r")|(" + _MON + r")\s+\d{1,2})"
    r"[,\s]+(\d{4})")
HK_QUARTER = re.compile(r"(FIRST|SECOND|THIRD|FOURTH)\s+QUARTER")
HK_KIND = re.compile(r"(INTERIM|ANNUAL|FINAL)\s+RESULTS")
HK_YEAR = re.compile(r"(?:19|20)(\d{2})")


def hk_period(title):
    """공시 제목 -> '2026년 3월 분기' 처럼. 못 읽으면 빈 문자열."""
    t = (title or "").upper()

    m = HK_ENDED.search(t)
    if m:
        span = HK_SPAN.get(m.group(1) or "") or ("연간" if m.group(2) == "YEAR" else "반기")
        mon = HK_MONTH.get(m.group(3) or m.group(4) or "")
        if mon:
            return f"{m.group(5)}년 {mon}월 {span}"

    # 연도는 제목 어딘가에 있다. 여러 개면 뒤엣것이 결산 연도다(2025/2026 처럼).
    years = HK_YEAR.findall(t)
    year = "20" + years[-1] if years else ""

    m = HK_QUARTER.search(t)
    if m and year:
        return f"{year}년 {HK_ORD[m.group(1)]}분기"

    m = HK_KIND.search(t)
    if m and year:
        return f"{year}년 " + ("반기" if m.group(1) == "INTERIM" else "연간")
    if year and "INTERIM" in t:
        return f"{year}년 반기"
    if year and "ANNUAL" in t:
        return f"{year}년 연간"
    return ""


def pack_en(r, mkt):
    """미국·홍콩은 원본이 영문이라 그대로도 읽힌다. 사전에 있으면 한글명을 쓰고
    없으면 영문명을 그대로 둔다 — 억지 음차는 오히려 못 알아보게 만든다.
    지어낸 표기가 아니므로 '기계 변환'(등급 0) 점선은 붙지 않는다.

    다만 홍콩은 원본이 '영문명'이 아니라 거래소 약칭이다(`BABA-W`, `PSBC`,
    `CMOC`). 그대로 두면 아는 회사도 못 알아보므로 NAMES 로 이름만 바꾼다."""
    cur = DICTS[mkt].NOTABLE.get(r["code"])
    # NOTABLE 은 ★까지 붙는 목록이라 이름만 고치고 싶을 때 쓸 수가 없다.
    # 그래서 시장마다 '이름만 바꾸는' NAMES 를 따로 둔다(없는 시장도 있다).
    ko = hand_ko(mkt, r["code"], cur[0] if cur else getattr(DICTS[mkt], "NAMES", {}).get(r["code"], ""))
    name = r.get("name", "")
    if not ko:
        ko = ai_ko(mkt, r["code"], name)                    # 사전에 없는 영문 이름 → 한국에서 부르는 이름(AI)
    # 미국의 time 은 장전/장후 구분, 홍콩의 time 은 실제 시각(HH:MM)이다.
    raw_time = r.get("time", "")
    timing = TIMING_KO.get(raw_time, "") if mkt == "us" else ""
    hhmm = raw_time if mkt == "hk" else ""
    live = LIVE.get(r["code"]) if mkt == "us" else None
    # **예정보다 일찍 낸 발표는 실제 날짜로 옮긴다**(11/02 루멘텀: 나스닥 예정 11/05, 실제 11/02). 실적 8-K 가 예정일 열흘 안쪽
    # 앞에서 잡혔으면 그 줄의 날짜를 접수일로 고친다 — 안 옮기면 오늘 칸에 없고 11/05 칸에 '미발표'로 남는다.
    if live and live.get("acc") and live.get("date") and live["date"] < r["date"] and \
            (date.fromisoformat(r["date"]) - date.fromisoformat(live["date"])).days <= 10:
        r = dict(r, date=live["date"])
    # **접수가 다음 날 아침이고 나스닥이 '장후'라 했으면 보도자료는 전날 저녁에 나갔다** — 외국 기업 6-K 는 보도자료 뒤 몇 시간
    # 지나 SEC 에 접수된다(11/03 그랩: 11/02 장후 발표, 6-K 는 11/03 08:16 접수 → 하루 늦게 '오늘 발표'로 보였다). 그땐 접수 시각을 안 쓴다.
    late_file = bool(live and live.get("accepted") and live["accepted"][:10] > r["date"] and raw_time == "time-after-hours")
    if live and live.get("date") == r["date"] and live.get("accepted") and not late_file:
        # 실제 8-K 접수 시각이 있으면 그걸 쓴다. 장전/장후도 거기서 다시 가른다
        # (나스닥이 발표가 끝난 날의 장전/장후 표시를 지우고 주는 일이 있다).
        hhmm = live["accepted"]
        hm = int(hhmm[11:13]) * 60 + int(hhmm[14:16])
        timing = "장전" if hm < 9 * 60 + 30 else "장후" if hm >= 16 * 60 else "장중"
    if not hhmm and mkt == "us" and r.get("accepted"):
        # 외국 회사 실적 6-K 의 SEC 접수 시각(동부) — 실제로 낸 시각이다.
        hhmm = r["accepted"]
        hm = int(hhmm[11:13]) * 60 + int(hhmm[14:16])
        timing = "장전" if hm < 9 * 60 + 30 else "장후" if hm >= 16 * 60 else "장중"
    est = None
    if not hhmm and mkt == "us" and timing and r["code"] in US_LAST_TIME:
        # 아직 안 낸 발표는 지난번 8-K 접수 시각으로 어림한다(장전·장후가 같을
        # 때만). 일괄 7:00·16:15 보다 회사마다 실제에 가깝다. 정확도는 0 이다.
        t = US_LAST_TIME[r["code"]]
        hm = int(t[:2]) * 60 + int(t[3:5])
        if (timing == "장전" and hm < 9 * 60 + 30) or (timing == "장후" and hm >= 16 * 60):
            est = to_kst(mkt, r["date"], r["date"] + " " + t, timing)[:2] + (0,)
    # 업종은 원본에 없다. 미국은 나스닥 스크리너에서 따로 받아둔 것을 붙인다.
    sec = r.get("sector", "") or SECTORS.get(mkt + ":" + r["code"], "")
    fy = r.get("fy", "")
    if mkt == "hk":
        fy = hk_period(fy) or fy
    kind = r.get("kind", "")
    if mkt == "us":
        kind = us_cal_q(fy) or kind
    return [r["date"], r["code"], ko or name,
            fy, kind,
            US_SECTOR_KO.get(sec, sec),
            MARKET_KO.get(r.get("market", ""), r.get("market", "")),
            name, 2, mkt, timing,
            # 미국은 나스닥이 시총을 같이 주고, 홍콩은 따로 받아둔 것을 붙인다.
            r.get("cap", 0) or CAPS.get(mkt + ":" + r["code"], 0)
            ] + list(est or to_kst(mkt, r["date"], hhmm, timing))


KR_KIND = {"잠정실적": "잠정실적", "분기보고서": "분기보고서", "반기보고서": "반기보고서", "사업보고서": "사업보고서",
           "IR예정": "예정(어닝콜 일정)"}


def kr_period(q):
    """'3Q26' -> '2026년 9월 분기'(달력 분기 — 다른 시장 결산기 칸과 같은 말). 못 읽으면 빈 문자열."""
    m = re.match(r"^([1-4])Q(\d\d)$", q or "")
    return f"20{m.group(2)}년 {int(m.group(1)) * 3}월 분기" if m else ""


def pack_eu(r):
    """유럽 — 다음 발표 예정일 줄. 이름은 사전(companies_eu)의 한글, 시각은 모른다(비움). 결산기 칸엔 '발표 예정(추정)'처럼."""
    c = companies_eu.COMPANIES.get(r["code"], {})
    k = "eu:" + r["code"]
    return [r["date"], r["code"], c.get("name") or r.get("name") or r["code"],
            "발표 예정" + (" (추정일)" if r.get("est") else ""), "", c.get("sector", ""), "", c.get("en") or r.get("name") or "",
            2, "eu", "", CAPS.get(k, 0)] + list(to_kst("eu", r["date"], "", ""))


def pack_kr(r):
    """한국 — 이름이 이미 한글이라 음차하지 않는다. 결산기 칸에 '2026년 9월 분기 · 잠정실적', 분기 칸에 '3Q'.
    시각: 지난 공시는 DART 접수일만 있어 비운다. 앞날(어닝콜 일정)은 예정 시각을 「경」으로(to_kst)."""
    q = r.get("q") or ""
    kind = KR_KIND.get(r.get("kind") or "", r.get("kind") or "")
    fy = " · ".join(x for x in (kr_period(q), kind) if x)
    k = "kr:" + r["code"]
    return [r["date"], r["code"], r.get("name") or r["code"], fy, q[:2] if kr_period(q) else q,
            r.get("sector", "") or SECTORS.get(k, ""),
            MARKET_KO.get(r.get("market", ""), r.get("market", "")),
            r.get("name") or "", 2, "kr", "", CAPS.get(k, 0)
            ] + list(to_kst("kr", r["date"], r.get("time") or "", ""))


try:
    RATES_NOW = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("rates", {})
except (OSError, ValueError):
    RATES_NOW = {}
# 원/달러는 그날 환율(caps.json, 하루 한 번 이상 갱신). 못 받았으면 고정값.
KRW_NOW = float(RATES_NOW.get("KRW") or USD_KRW)


JP_NOCAP_REV = 1e11        # 엔 — 최근 1년 매출 1,000억 엔


def has_history(key):
    """실적 시계열이 한 해치 이상 실려 있나 — 분기 넷, 반기 둘. 연간뿐이거나 없으면 아니다(회원님 12/2: 과거 실적 없는 회사는 의미 없다)."""
    rec = FIN.get(key)
    if not rec or not rec.get("points"):
        return False
    f = pack_fin(rec) or {}
    n = {"Q": 4, "H": 2}.get(f.get("freq"))
    return bool(n) and len([p for p in (f.get("points") or []) if len(p) > 1 and p[1]]) >= n


def nocap_keep_jp(packed):
    """시총이 비어 있는 일본 회사 중 규모 필터(1조 원↑ 등)를 통과시킬 회사.

    회원님 12/1: "분류도 안 돼 있고 시총도 실적도 안 뜨는 애들은 뭐냐 — 볼만한 회사 없으면 다 버려라."
    시총 수집(야후)은 도쿄 코드(.T)만 받아, 나고야·후쿠오카·삿포로 단독 상장과 초소형주 132곳이 시총 없이 남았고
    '아직 못 받은 큰 회사일 수 있다'(히로세전기 사례)는 규칙 때문에 필터를 그냥 통과해 큰 회사들 사이에 섞였다.
    지금은 **최근 1년 매출 1,000억 엔 이상**(실적이 실린 회사)이거나 markets.JP_NOCAP_KEEP 에 적힌 회사만 통과시킨다 —
    시총을 못 받은 큰 회사는 매출로 남는다. 시총을 지어 넣지 않는다. 필터를 끄면 전부 보인다."""
    keep = set()
    for k in {p[9] + ":" + p[1] for p in packed if p[9] == "jp" and not p[11]}:
        if k in JP_NOCAP_DROP:
            continue
        if k in JP_NOCAP_KEEP:
            keep.add(k)
            continue
        f = FIN_PK.get(k) or {}
        pts = [p[1] for p in (f.get("points") or []) if len(p) > 1 and p[1]]
        n = {"Q": 4, "H": 2}.get(f.get("freq"), 1)
        # 한 해치(분기 넷·반기 둘)가 다 있어야 한다 — 과거 실적이 없으면 분석을 못 한다(회원님 12/2). 쌓이면 저절로 통과한다.
        if f.get("freq") in ("Q", "H") and len(pts) >= n and sum(pts[-n:]) >= JP_NOCAP_REV and (f.get("cur") or "JPY") == "JPY":
            keep.add(k)
    print(f"  시총 없는 일본 회사 중 규모 필터를 통과시키는 큰 회사: {len(keep):,}곳 — {' '.join(sorted(k[3:] for k in keep))}")
    return sorted(keep)


def gp_kr(on_screen):
    """한국 회사 GP — data/gp_q.json(stockanalysis, scrape_fin_intl.write_gp)과 같은 꼴 {열쇠: [통화, 첫 분기 번호, [GP…], [매출…]]}(백만 단위).
    financials_kr.json 의 points 에 gp 가 있다. 작아서(회사 수십 곳) 페이지에 싣고, 화면의 cmpLoadGP 가 gp_q.json 과 합친다."""
    def mil(v):
        x = v / 1e6
        return round(x) if abs(x) >= 100 else round(x, 2)
    out = {}
    for k, rec in FIN.items():
        if not k.startswith("kr:") or k not in on_screen:
            continue
        cells = {}
        for p_ in rec.get("points") or []:
            lab = q_label(p_["end"]) if p_.get("end") else p_.get("label")
            m_ = re.match(r"^([1-4])Q(\d\d)$", lab or "")
            if not m_ or p_.get("gp") is None or not p_.get("rev"):
                continue
            cells[(2000 + int(m_.group(2))) * 4 + int(m_.group(1)) - 1] = (mil(p_["gp"]), mil(p_["rev"]))
        if cells:
            a, b = min(cells), max(cells)
            out[k] = [rec.get("cur") or "KRW", a, [cells.get(i, (None, None))[0] for i in range(a, b + 1)],
                      [cells.get(i, (None, None))[1] for i in range(a, b + 1)]]
    return out


def load_fx(fin_packed):
    """data/fx_q.json 에서 사이트 실적에 쓰인 통화만(크기를 줄인다). 없으면 빈 것 — 비교 화면은 그 통화 회사를 '환율 없음'으로 적는다."""
    try:
        rates = json.loads((HERE / "data" / "fx_q.json").read_text(encoding="utf-8")).get("rates") or {}
    except (OSError, ValueError):
        return {}
    used = {(v or {}).get("cur") for v in fin_packed.values()}
    return {c: r for c, r in rates.items() if c in used}


def audit_gaps(packed, fin, seg):
    """**빈칸·누락을 스스로 찾는다**(회원님 11/01: "내가 일일이 말하지 않아도 빈칸 있는 회사, 3분기 발표했는데 빠진 회사,
    영업이익 빠진 회사, 2018년부터 있는데 못 잡은 회사를 전부 싹 잡아내게"). 빌드마다 data/audit_gaps.json 에 시총 큰 순으로 적고
    로그에 센다. 수집기들(scrape_fin·scrape_fin_intl·scrape_seg_pr)과 실시간 서버가 이 목록을 **먼저** 다시 받는다.
      gap      1Q18 이후 실적 차트 가운데가 빈 회사(빈 분기 이름)
      stale    실적을 발표했는데(캘린더 날짜가 지났는데) 그 분기 숫자가 없는 회사
      seg      실적 차트 마지막 분기는 있는데 사업부 차트 마지막 분기가 뒤처진 회사
      opi      최근 12분기 중 영업이익이 빈 분기가 있는 회사
      short    시총 1조 원 이상인데 실적이 2019년 뒤에야 시작하는 회사(옛 이력을 못 잡았을 수 있다)"""
    fx = KRW_NOW
    cap, last_ann = {}, {}
    today = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
    for p in packed:
        k = p[9] + ":" + p[1]
        cap[k] = max(cap.get(k, 0), p[11] or 0)
        try:
            d = date.fromisoformat(p[0])
        except ValueError:
            continue
        if 2 <= (today - d).days <= 60 and str(p[1]) and (k not in last_ann or d > last_ann[k]):
            last_ann[k] = d

    def idx(l):
        m = re.match(r"^(\d)([QH])(\d\d)$", l or "")
        return (int(m.group(3)) * (4 if m.group(2) == "Q" else 2) + int(m.group(1)) - 1, m.group(2)) if m else (None, None)

    def lab_end(l):                            # 분기 이름 -> 그 분기가 끝나는 날(달력 기준 어림)
        m = re.match(r"^(\d)([QH])(\d\d)$", l or "")
        if not m:
            return None
        n, kind, y = int(m.group(1)), m.group(2), 2000 + int(m.group(3))
        mo = n * 3 if kind == "Q" else n * 6
        return date(y, mo, 28)
    out = {c: [] for c in ("gap", "stale", "seg", "opi", "short")}
    for k, f in fin.items():
        pts = [q for q in (f.get("points") or []) if labFrom18_py(q[0])]
        if len(pts) < 2 or f.get("freq") not in ("Q", "H"):
            continue
        won = cap.get(k, 0) * 1e9 * fx
        ii = [idx(q[0]) for q in pts]
        miss = [pts[a - 1][0] + "→" + pts[a][0] for a in range(1, len(pts))
                if ii[a][0] is not None and ii[a - 1][0] is not None and ii[a][0] - ii[a - 1][0] > 1]
        if miss:
            out["gap"].append([k, won, ", ".join(miss[:4])])
        la = last_ann.get(k)
        le = lab_end(pts[-1][0])
        # **마지막 점의 실제 종료일**로 잰다. 분기 이름(달력)으로 재면 회계 분기가 어긋난 회사(CASY 7월 말 분기 =
        # 2Q26)가 '발표했는데 없음'으로 잡혔다. 발표는 분기 끝나고 석 달 안에 나오므로, 마지막 점이 끝난 지 95일
        # (반기 회사는 200일)이 넘어 발표가 있으면 그건 우리에게 없는 새 분기다.
        try:
            raw_end = max(date.fromisoformat(q["end"]) for q in (FIN.get(k) or {}).get("points") or [] if q.get("end"))
            le = raw_end + timedelta(days=(200 if f.get("freq") == "H" else 95) - 75)
        except (ValueError, TypeError):
            pass
        if la and le and (la - le).days > 75:
            out["stale"].append([k, won, f"발표 {la.isoformat()} · 우리 마지막 {pts[-1][0]}"])
        s = seg.get(k)
        if s and s.get("pts"):
            sl = s["pts"][-1][0]
            if idx(sl)[0] is not None and idx(pts[-1][0])[0] is not None and idx(sl)[1] == idx(pts[-1][0])[1] \
                    and idx(sl)[0] < idx(pts[-1][0])[0]:
                out["seg"].append([k, won, f"사업부 {sl} · 실적 {pts[-1][0]}"])
        no_opi = [q[0] for q in pts[-12:] if q[2] is None]
        if no_opi and len(no_opi) < len(pts[-12:]):
            out["opi"].append([k, won, ", ".join(no_opi[:6])])
        if won >= 1e12 and idx(pts[0][0])[0] is not None and idx(pts[0][0])[0] > idx("4Q19")[0]:
            out["short"].append([k, won, f"첫 분기 {pts[0][0]}"])
    for c in out:
        out[c].sort(key=lambda r: -r[1])
    big = {c: sum(1 for r in out[c] if r[1] >= 1e12) for c in out}
    payload = {"ts": datetime.now(timezone.utc).isoformat(timespec="minutes"),
               "counts": {c: len(v) for c, v in out.items()}, "big": big,
               "items": {c: [[r[0], round(r[1] / 1e12, 2), r[2]] for r in v[:600]] for c, v in out.items()}}
    (HERE / "data" / "audit_gaps.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                                                   encoding="utf-8")
    print("  빈칸 점검(전체 · 시총 1조↑): " + " · ".join(f"{c} {len(out[c]):,}({big[c]:,})" for c in out))
    for c in ("stale", "seg", "gap"):
        top = [f"{r[0]} {r[2]}" for r in out[c][:5]]
        if top:
            print(f"    {c} 큰 회사: " + " / ".join(top))


def labFrom18_py(l):
    m = re.match(r"^\d[QH](\d\d)$", l or "")
    return int(m.group(1)) >= 18 if m else True


def pack_fcst(packed):
    """상세창의 연간 표(직전년도 실적 · 당해 · 차기 · 차차기 + PER·PBR·PSR).

    `scrape_fcst.py` 가 받은 것을 화면에 실린 종목만 눕혀 싣는다. 원화 환산은
    **사이트가 이미 쓰는 시총**(달러, 고정 환율)과 그 소스의 현지 통화 시총의
    비로 한다 — 그래야 상세창 위의 「약 115.4조원」과 표의 숫자가 같은 잣대다.
    주가 통화와 재무 통화가 다르면(위안으로 보고하는 홍콩 회사·미국 ADR) 이
    비가 성립하지 않으므로 그 종목은 표를 안 낸다(틀린 표보다 없는 표가 낫다).
    """
    p = HERE / "data" / "forecast.json"
    try:
        RATES = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("rates", {})
    except (ValueError, OSError):
        RATES = {}
    try:
        stocks = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError):
        return {}
    cap = {}
    for r in packed:
        k = r[9] + ":" + r[1]
        cap[k] = max(cap.get(k, 0), r[11] or 0)
    out = {}
    recent = (date.today() - timedelta(days=120)).isoformat()
    for k, rec in stocks.items():
        ys = rec.get("years") or []
        if k not in cap or not ys or not rec.get("mcap") or not cap[k]:
            continue
        # 주가 통화와 재무 통화가 다르면(위안으로 보고하는 홍콩 회사 등) 시총 비율을
        # 못 쓴다. 대신 caps.json 의 환율로 재무 통화를 바로 원화로 옮기고, 시총도
        # 재무 통화로 바꿔 배수를 낸다. 환율이 없는 통화면 표를 안 낸다.
        fx = None
        if rec.get("curFin") and rec.get("curPrice") and rec["curFin"] != rec["curPrice"]:
            fx = RATES.get(rec["curFin"])
            if not fx:
                continue
        # 결산은 끝났지만 아직 발표 전인 해는 소스가 실적(est=0)으로 표시하는데
        # 숫자는 추정 평균이다(애플 2026-09 등). 실적은 천 단위로 떨어지고
        # 평균은 안 떨어진다 — 마지막 실적 해가 넉 달 안에 끝났으면 그걸로 가린다.
        act = [y for y in ys if not y.get("est")]
        est = [y for y in ys if y.get("est")]
        if act and act[-1]["end"] >= recent:
            r = act[-1].get("rev")
            if r is not None and abs(r - round(r / 1000) * 1000) > 0.5:
                est.insert(0, dict(act.pop(), est=1))
        if not act:
            continue
        rows = [act[-1]] + est[:1]
        out[k] = {
            "y": [[y["end"], y.get("rev"), y.get("opi"), y.get("ni"), y.get("eps"), y.get("est", 0)]
                  for y in rows],
            "n": [(rec.get("next") or {}).get("rev"), (rec.get("next") or {}).get("eps")],
            # 자본(equity)은 소스가 **주가 통화**로 준다(도요타 ADR: 시총÷자본 = pb 0.976, 둘 다 달러). 재무 통화로 따로 셀 때는
            # 같이 옮겨야 PBR 이 맞는다 — 안 옮겨 도요타 PBR 이 171.7 로 떴다(11/01).
            "m": cap[k] * 1e9 * fx if fx else rec["mcap"],
            "e": (rec["equity"] * fx / RATES.get(rec["curPrice"], 1.0)) if fx and rec.get("equity") else rec.get("equity"),
            "p": None if fx else rec.get("price"),
            # 나스닥 연간 EPS 컨센서스(미국) — 차기·차차기 순이익에 쓴다.
            # 통화가 갈리는 종목(ADR)은 나스닥 EPS 가 'ADR 한 주당 달러'라 재무 통화 주식 수에 곱하면 틀린다 — 안 쓴다.
            "q": [] if fx else [[y[0], y[1]] for y in rec.get("ny") or []],
            # Business Insider 연간 추정 [결산연도, 매출, 영업이익(EBIT), 순이익] — 차기·차차기.
            "b": [y[:4] for y in rec.get("by") or []],
            # 현지 통화 1단위가 몇 원인가 — 시총 두 개의 비.
            # 현지 통화 1단위가 몇 원인가 — 그날 환율로(예전엔 시총 두 개의 비였는데, 그 시총이 줄마다 달라 틀렸다).
            "k": KRW_NOW / fx if fx else (KRW_NOW / RATES_NOW[rec["curPrice"]] if RATES_NOW.get(rec.get("curPrice"))
                                         else cap[k] * 1e9 * KRW_NOW / rec["mcap"]),
            "ts": (rec.get("ts") or "")[:10],
        }
    # 연간 실적 원문 값(data/financials_hand.json 의 ann {결산일: [매출, 영업이익, 순이익]}) — 소스가 다른 기준으로 준 해를 덮는다.
    # 스페이스X 2025 영업이익: stockanalysis −20.6억 · 424B4 원문 −25.9억(회원님 12/15). 분기 넷의 합과 맞는 쪽.
    try:
        hand = json.loads((HERE / "data" / "financials_hand.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        hand = {}
    for k, rec in hand.items():
        if k in out and rec.get("ann"):
            for y in out[k]["y"]:
                v = rec["ann"].get(y[0])
                if v and not y[5]:
                    y[1], y[2], y[3] = v
    return out


def ann_kr(ann, packed):
    """한국 연간 표 — 직전년도 실적(DART) · 당해 · 차기 · 차차기 컨센서스(data/forecast_kr.json, kr_pack.py · 회원님 12/9).
    원 단위라 환산이 없다(k=1). PER·PBR·PSR 은 화면이 시총(m)·자본(e)·순이익으로 낸다."""
    try:
        stocks = json.loads((HERE / "data" / "forecast_kr.json").read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError):
        return ann
    keys = {r[9] + ":" + r[1] for r in packed}
    n = 0
    for code, r in stocks.items():
        k = "kr:" + code
        a = r.get("act") or {}
        if k not in keys or a.get("rev") is None or not r.get("mcap"):
            continue
        est = sorted(r.get("est") or [], key=lambda e: e["fy"])
        # 컨센서스 순이익은 비지배 포함(당기순이익)이라 직전년도도 같은 잣대(ni_total)로 — 섞으면 PER 이 엇갈린다
        a_ni = a.get("ni_total") if a.get("ni_total") is not None else a.get("ni")
        ys = [[f"{a.get('fy', 2025)}-12-31", a.get("rev"), a.get("op"), a_ni, None, 0]]
        cur = [e for e in est if e["fy"] == a.get("fy", 2025) + 1]
        if cur:
            e = cur[0]
            ys.append([f"{e['fy']}-12-31", e.get("rev"), e.get("op"), e.get("ni"), None, 1])
        ann[k] = {"y": ys, "n": [None, None], "m": r["mcap"], "e": r.get("equity"), "p": None, "q": [],
                  "b": [[e["fy"], e.get("rev"), e.get("op"), e.get("ni")] for e in est if e["fy"] > a.get("fy", 2025) + 1],
                  "k": 1.0, "ts": (r.get("cons_asof") or "")[:10]}
        n += 1
    print(f"  한국 연간 표(컨센서스): {n}곳")
    return ann


_FX_Q = {}


GEO_WORD = re.compile(r"미국|북미|남미|중남미|중미|아메리카|미주|유럽|아시아|일본|중국|중화권|한국|대한민국|캐나다|해외|국내|기타|EMEA|중동|아프리카|태평양|"
                      r"인터내셔널|글로벌|지역|PRC|영국|독일|호주|국가|콜롬비아|멕시코|브라질|인도|대만|홍콩")   # 사업부 칸에 든 지역 이름 가리기


GEO_WORD_PURE = re.compile(r"대중화권|" + GEO_WORD.pattern + r"|본토|아태|APJ|APAC|APA|LATAM|EMEIA|EME|CIS|네시아|싱가포르|프랑스|말레이시아|네덜란드|아일랜드|이탈리아|이스라엘|러시아|스위스|태국|"
                      r"오세아니아|필리핀|베트남|폴란드|칠레|스페인|노르웨이|스웨덴|덴마크|핀란드|벨기에|룩셈부르크|오스트리아|포르투갈|그리스|헝가리|체코|루마니아|터키|튀르키예|"
                      r"우크라이나|카자흐스탄|아랍에미리트|UAE|사우디아라비아|이집트|나이지리아|남아공|공화국|파키스탄|방글라데시|스리랑카|페루|아르헨티나|우루과이|파라과이|볼리비아|"
                      r"에콰도르|코스타리카|온두라스|자메이카|바하마|푸에르토리코|카리브해?|뉴질랜드|마카오|아세안|동남아(?:시아)?|동북아(?:시아)?|구미|[북중남]+미|신흥국?|선진국?|세계|연합|"
                      r"(?i:americas?|europe|asia|pacific|north|south|latin|western|eastern|united states|japan|china|international|domestic|rest of world)|"
                      r"시장|사업부?|부문|자회사|법인|본사|소재국|매출|판매|영업|수출|내수|지방|제외|포함|전체|합계|총계|미구분|미배분|이외|그 외|그 밖의?|및|외|내|옛|구분|구 기준|비 |"
                      r"[동서남북중]+부?|[\s·,()&/\-–~+’'.]")


def _geo_name(n):
    """이름이 지역뿐인가 — '북미 사업부'는 그렇다, '식음 서비스 (미국)'은 아니다(아라마크의 사업부 이름이다)."""
    return not GEO_WORD_PURE.sub("", n)


US_NOTE_AX = {}      # 열쇠 -> {"seg", "geo"} — us_notes.json 이 그린 축. 원문 대조를 거쳤으니 AI 시계열이 통째로 갈아치우지 못하게 한다


def _note_tail(g, cur, h, revs):
    """수집기 그림(cur)이 더 새 분기를 갖고 있으면 같은 줄에 이어 붙인다(손값과 같은 규칙). 줄은 ① 한글 이름 ② 공시 영문 이름(en)을
    seg_ko 로 옮긴 것 ③ 겹치는 분기의 값(1% 안, 두 칸 이상)으로 짝짓는다. 큰 줄(5%+)이 다 있는 분기만 — 반쪽 막대를 안 만든다."""
    if not cur or not cur.get("pts") or not g["pts"]:
        return 0
    last = _lab_key(g["pts"][-1][0])
    new = [r for r in cur["pts"] if _lab_key(r[0]) > last and any(x is not None for x in r[1:])]
    if not new:
        return 0
    al = {nm: j for j, nm in enumerate(g["names"])}
    for j, es in enumerate(h.get("en") or []):
        for e in es:
            for y in (ISO_KO.get(e), seg_ko(e)):
                if y:
                    al.setdefault(y, j)
    ours = {r[0]: r for r in g["pts"]}
    mp = {}
    for i, nm in enumerate(cur["names"]):
        j = al.get(nm)
        if j is None:
            sh = [(r[i + 1], ours[r[0]]) for r in cur["pts"] if r[0] in ours and r[i + 1]]
            hit = [jj for jj in range(len(g["names"]))
                   if sum(1 for x, o in sh if o[jj + 1] and abs(o[jj + 1] - x) <= .01 * abs(x)) >= max(2, .8 * len(sh))]
            j = hit[0] if len(hit) == 1 else None
        if j is not None and j not in mp.values():
            mp[i] = j
    rest = g["names"].index(h["rest"]) if h.get("rest") in g["names"] else None
    lr = g["pts"][-1]
    tot = sum(x for x in lr[1:] if x) or 1
    must = {j for j in range(len(g["names"])) if j != rest and (lr[j + 1] or 0) >= .05 * tot}
    n = 0
    for r in sorted(new, key=lambda r: _lab_key(r[0])):
        row = [r[0]] + [None] * len(g["names"])
        for i, j in mp.items():
            row[j + 1] = r[i + 1]
        if any(row[j + 1] is None for j in must):
            break
        rev = revs.get(r[0])
        if rest is not None and row[rest + 1] is None and rev:      # '기타 지역' = 총매출 − 적힌 나라들
            d = rev - sum(x for x in row[1:] if x)
            row[rest + 1] = d if d > 0 else None
        s = sum(x for x in row[1:] if x)
        if rev and not .85 <= s / rev <= 1.15:
            break
        g["pts"].append(row)
        n += 1
    return n


def _live(g):
    return [r for r in (g or {}).get("pts") or [] if any(x is not None for x in r[1:])]


def _weak_pic(g, k):
    """뒤 규칙이 어차피 뺄 그림인가 — 두 해 넘게 멈췄거나 최근 네 분기가 줄 하나뿐."""
    live = _live(g)
    fp = (FIN_PK.get(k) or {}).get("points") or []
    if not live or not fp:
        return not live
    a, b = _lab_key(live[-1][0]), _lab_key(fp[-1][0])
    return (b[0] - a[0]) * 4 + b[1] - a[1] > 8 or all(sum(x is not None for x in r[1:]) <= 1 for r in live[-4:])


def _is_region(g):
    """이름이 다 지역인 그림(사업부 자리에 선 지역 그림)."""
    live = _live(g)[-4:]
    nm = [n for j, n in enumerate((g or {}).get("names") or []) if any(r[j + 1] is not None for r in live)]
    return bool(nm) and ((g or {}).get("ax") == "지역" or all(_geo_name(n) for n in nm))


def _twin_cols(sg, g):
    """사업부 그림의 줄 -> 지역 그림의 같은 줄. 이름이 같고 값이 2% 안이거나, 이름이 달라도 세 분기 넘게 0.5% 안."""
    gm = {r[0]: r for r in g["pts"]}
    out = {}
    for j, n in enumerate(sg["names"]):
        best = None
        for i, m in enumerate(g["names"]):
            if i in out.values():
                continue
            sh = [(r[j + 1], gm[r[0]][i + 1]) for r in sg["pts"] if r[0] in gm and r[j + 1] is not None and gm[r[0]][i + 1] is not None]
            tol, need = (.02, 1) if m == n else (.005, 3)
            ok = sum(abs(a - b) <= tol * max(abs(a), abs(b), 1) for a, b in sh)
            if ok >= need and ok >= 3 * (len(sh) - ok) and (best is None or (m == n, ok) > best[0]):
                best = ((m == n, ok), i)
        if best:
            out[j] = best[1]
    return out


def _rows_to_geo(sg, g):
    """사업부 자리에서 빼는 지역 그림에만 있던 분기를 지역 그림으로 옮긴다 — 줄이 다 짝지어진 분기만(값의 98%)."""
    mp = _twin_cols(sg, g)
    have = {r[0]: r for r in g["pts"]}
    n = 0
    for r in sg["pts"]:
        tot = sum(abs(x) for x in r[1:] if x)
        if not tot or any(x is not None for x in (have.get(r[0]) or [0])[1:]):
            continue
        if sum(abs(r[j + 1]) for j in mp if r[j + 1]) < .98 * tot:
            continue
        row = [r[0]] + [None] * len(g["names"])
        for j, i in mp.items():
            row[i + 1] = r[j + 1]
        if r[0] in have:
            g["pts"].remove(have[r[0]])
        g["pts"].append(row)
        n += 1
    g["pts"].sort(key=lambda r: _lab_key(r[0]))
    return n


def _left_behind(sg, g):
    """사업부 그림(sg)을 빼면 사라지는 분기 수(1Q18~). 지역 이름뿐인 그림은 지역 그림에 그 분기가 없을 때만,
    사업부 이름이 섞인 그림(아라마크 유니폼 · 게르다우 특수강)은 그 분기 값의 90% 가 지역 그림에 같은 값으로 없을 때도 센다."""
    have = {r[0]: [x for x in r[1:] if x] for r in _live(g)}
    pure = _is_region(sg) and all(_geo_name(n) for n in sg["names"])
    n = 0
    for r in _live(sg):
        if int(r[0][2:]) < 18:
            continue
        q = list(have.get(r[0]) or [])
        if q and not pure:
            tot, hit = sum(abs(x) for x in r[1:] if x), 0
            for x in r[1:]:
                m = next((y for y in q if x and abs(x - y) <= .02 * max(abs(x), abs(y))), None)
                if m is not None:
                    q.remove(m)
                    hit += abs(x)
            q = hit >= .9 * tot
        n += not q
    return n


GEO_MOVED = [0]      # 사업부 자리에서 뺀 지역 그림에만 있던 분기를 지역 그림으로 옮긴 칸


def _split_region(sg, g, revs):
    """사업부 그림(sg)에 지역 그림(g)과 같은 줄이 들어 있을 때. None = 통째로 지역 그림이라 뺄 것 · 숫자 = 지역 줄만 있던 분기를 걷어낸 수(0 이면 그대로) ·
    False = 지역 줄이 사업부 줄에 덧붙어 합이 매출을 넘긴 것(줄째 떼는 옛 규칙으로)."""
    mp = _twin_cols(sg, g)
    live = [r for r in _live(sg) if int(r[0][2:]) >= 18] or _live(sg)
    if not mp or not live:
        return 0
    reg = [j for j, n in enumerate(sg["names"]) if j in mp or _geo_name(n)]
    cover = lambda rows, js: sum(abs(r[j + 1]) for r in rows for j in js if r[j + 1]) / (sum(abs(x) for r in rows for x in r[1:] if x) or 1)
    own = {r[0] for r in _live(g)}
    whole = cover(live[-4:], mp) >= .9
    if whole and not all(_geo_name(sg["names"][j]) for j in mp) and len(live) >= len([l for l in own if int(l[2:]) >= 18]):
        return 0                       # 이름은 사업부인데 값만 같다(ACOG '제품 순매출' = '미국') — 뒤의 '같은 그림 두 벌' 규칙이 하나를 고른다
    area = lambda r: cover([r], reg) >= .95                                                           # 지역 줄뿐인 분기
    if all(area(r) for r in live) and cover(live[-8:], mp) < .5:
        return 0                       # 지역으로 나눈 사업부인데 지역 그림과 나눔이 다르다(AGCO 북미·남미·유럽중동 ↔ 나라별) — 둘 다 둔다
    twice = lambda r: area(r) and (whole or r[0] in own or int(r[0][2:]) < 18)                        # … 이고 지역 그림에 있는 분기
    if not whole and not any(twice(r) for r in live):
        rt = sorted(sum(x for x in r[1:] if x) / revs[r[0]] for r in live if revs.get(r[0]) and any(r[j + 1] for j in mp))[-8:]
        return False if rt and rt[len(rt) // 2] >= 1.1 else 0
    keep = [r for r in _live(sg) if not twice(r)]
    cols = [j for j in range(len(sg["names"])) if any(r[j + 1] is not None for r in keep)]
    if whole or not keep or len([j for j in cols if j not in reg]) < 2:       # 지역 그림이다 — 여기에만 있던 분기는 지역 그림으로 옮긴다
        GEO_MOVED[0] += _rows_to_geo(sg, g) + _note_head(g, {"names": sg["names"], "pts": [r for r in sg["pts"] if area(r)]}, revs, "지역", mp)
    if not keep or len([j for j in cols if j not in reg]) < 2:
        return None if _left_behind(sg, g) < 4 else 0
    new, old = _lab_key(max(revs, key=_lab_key)) if revs else (0, 0), _lab_key(keep[-1][0])
    if (new[0] - old[0]) * 4 + new[1] - old[1] > 8 and _left_behind(sg, g) >= 8:
        return 0                       # 걷어내면 옛 분기만 남아 '두 해 넘게 멈춘 그림'으로 통째로 빠진다(팬퍼시픽 — 옛 업태별 14분기 + 지금 지역별) — 그대로 둔다
    n = len(_live(sg)) - len(keep)
    sg["names"] = [sg["names"][j] for j in cols]
    sg["pts"] = [[r[0]] + [r[j + 1] for j in cols] for r in keep]
    return n


def _nkey(n):
    """띄어쓰기·가운뎃점만 다른 이름을 같은 줄로 — '아시아태평양' = '아시아·태평양', 'EMEA(유럽·중동·아프리카)' = '유럽·중동·아프리카'."""
    return re.sub(r"[\s·&,/]", "", re.sub(r"^EMEA\((.+)\)$", r"\1", n))


def _note_head(g, cur, revs, what, same=None):
    """새 그림이 회사가 새로 짠 기준의 분기만 담았고 그 앞에 총매출과 맞는(3% 안) 옛 분기가 이어져 있으면 옛 줄을 그대로 앞에 둔다.
    줄 이름이 다 같으면 그냥 잇고, 나눔이 다르면 세 분기 넘을 때만 잇고 바뀐 자리에 점선을 긋는다(인그리디언 — 2023년 지역 부문 → 용도 부문)."""
    first = _lab_key(g["pts"][0][0])
    run, last = [], first
    for r in reversed([r for r in _live(cur) if _lab_key(r[0]) < first and int(r[0][2:]) >= 18]):
        k, s = _lab_key(r[0]), sum(x for x in r[1:] if x)
        if (last[0] - k[0]) * 4 + last[1] - k[1] > 2:
            break
        if not revs.get(r[0]) or not .97 <= s / revs[r[0]] <= 1.03 or sum(1 for x in r[1:] if x) < 2:
            continue                   # 합이 안 맞는 분기는 건너뛴다(한 분기까지 — 둘이면 위에서 끊긴다)
        run.append(r)
        last = k
    use = [j for j in range(len(cur["names"])) if any(r[j + 1] for r in run)]
    ours = {}
    for i, n in enumerate(g["names"]):
        ours.setdefault(_nkey(n), i)
    pos, new = {}, []
    for j in use:
        i = (same or {}).get(j, ours.get(_nkey(cur["names"][j])))        # same: 값으로 짝지은 줄(페이오니아 '중국' = '중화권')
        if i is None or i in pos.values():
            new.append(j)
        else:
            pos[j] = i
    if not run or (new and len(run) < 3):
        return 0
    for j in new:
        n = cur["names"][j]
        g["names"].append(n if n not in g["names"] else n + "(옛 구분)")
        pos[j] = len(g["names"]) - 1
        for r in g["pts"]:
            r.append(None)
    head = []
    for r in reversed(run):
        row = [r[0]] + [None] * len(g["names"])
        for j in use:
            row[pos[j] + 1] = r[j + 1]
        head.append(row)
    if new:
        g["marks"] = [[g["pts"][0][0], what + " 기준 바뀜"]] + (g.get("marks") or [])
    g["pts"] = head + g["pts"]
    return len(head)


def us_notes_fill(seg, geo_out, hand_ax, on_screen):
    """**SEC 재무제표 주석 자료에서 뽑은 지역·사업부 매출로 미국 빈칸을 메운다**(12/24 — 회원님 "매출별, 지역별 브렉다운 꼼꼼히").
    10-Q·10-K 주석에는 있는데 수집기가 못 고른 축이다 — 두 축이 겹쳐 적힌 것(넷플릭스 지역=지역×스트리밍), 소계가 섞인 것, 나라 몇 곳만 적힌 것.
    data/us_notes.json 의 stocks 는 원문 대조를 거친 것(한글 이름), mode A = 화면에 없던 축, B = 합이 매출과 안 맞던 그림을 바꾸는 것.
    cells 는 지금 그림의 빈 분기 — 값으로 줄을 짝지은 것. 손값 파일(seg_hand)에 그 축이 있으면 손대지 않는다."""
    raw = _read_stocks("us_notes.json")
    n = Counter()
    late, have = [], []
    for k, axes in (raw.get("stocks") or {}).items():
        if k not in on_screen:
            continue
        revs = {p[0]: p[1] for p in (FIN_PK.get(k) or {}).get("points") or [] if p[1]}
        for ax, G in (("geo", geo_out), ("seg", seg)):
            h = axes.get(ax)
            if not h or len(h.get("names") or []) < 2 or ax in hand_ax.get(k, ()):
                continue
            rows = {}
            for r, (lab, _rv) in zip(h["pts"], seg_align(h["pts"], FIN.get(k))):
                if re.match(r"\d[QH]\d\d$", lab or "") and lab not in FIN_DROP.get(k, ()) and any(x for x in r[1:]):
                    rows[lab] = [lab] + [int(x) if x else None for x in r[1:]]
            if len(rows) < 3:
                continue
            cur = G.get(k)
            if _weak_pic(cur, k):                      # 뒤에서 어차피 빠질 그림(멈춤·한 줄)은 없는 것으로 본다
                cur = None
            g = {"names": list(h["names"]), "pts": [rows[l] for l in sorted(rows, key=_lab_key)]}
            if cur and ax == "seg" and _is_region(cur) and not _is_region(g):
                if _weak_pic(geo_out.get(k), k) and "geo" not in hand_ax.get(k, ()):     # 사업부 자리에 서 있던 지역 그림은 제자리로 보낸다
                    geo_out[k] = {"names": cur["names"], "pts": cur["pts"], "ax": "지역"}
                    n["geo", "사업부 자리에서 옮김"] += 1
                cur = None
            live = _live(cur)
            if h.get("mode") != "B" and len(live) >= .6 * len(rows):
                n[ax, "이미 있음"] += 1
                have.append(k + "/" + ax)
                continue
            n[ax, "이은 분기"] += _note_tail(g, cur, h, revs)
            if _weak_pic(g, k):                        # 두 해 넘게 멈춘 자료 — 세워도 뒤 규칙이 뺀다. 그 사이 멀쩡한 사업부 그림만 건드린다(WW · 도널리)
                n[ax, "멈춘 자료라 안 씀"] += 1
                continue
            if h.get("mode") == "B" and cur:
                n[ax, "앞에 둔 옛 기준 분기"] += _note_head(g, cur, revs, "지역" if ax == "geo" else "사업부")
            if live:
                a, b = _lab_key(g["pts"][-1][0]), _lab_key(live[-1][0])
                if (b[0] - a[0]) * 4 + b[1] - a[1] > 2:           # 지금 그림이 더 새것 — 바꾸면 최근 분기가 사라진다
                    late.append(k + "/" + ax)
                    continue
            if ax == "geo":
                g["ax"] = "지역"
            elif h.get("ax"):
                g["ax"] = h["ax"]
            if h.get("marks"):
                g["marks"] = h["marks"] + g.get("marks", [])
            G[k] = g
            US_NOTE_AX.setdefault(k, set()).add(ax)
            n[ax, "바꿈" if live else "새로"] += 1
            n[ax, "칸"] += len(g["pts"])
    for k, axes in (raw.get("cells") or {}).items():
        for ax, G in (("geo", geo_out), ("seg", seg)):
            g = G.get(k)
            if not g or not axes.get(ax) or ax in hand_ax.get(k, ()) or ax in US_NOTE_AX.get(k, ()):
                continue
            idx = {nm: j for j, nm in enumerate(g["names"])}
            got = 0
            for lab, cells in axes[ax].items():
                hit = {idx[nm]: v for nm, v in cells.items() if nm in idx and v}
                if len(hit) < 2 or sum(hit.values()) < .95 * sum(v for v in cells.values() if v) or lab in FIN_DROP.get(k, ()):
                    continue
                row = next((r for r in g["pts"] if r[0] == lab), None)
                if row is None:
                    row = [lab] + [None] * len(g["names"])
                    g["pts"].append(row)
                elif any(x is not None for x in row[1:]):
                    # 이미 값이 있으면 손대지 않는다. 단 그 값이 **다른 분기 값을 통째로 복사한 것**이면(알파프로테크 4Q22 = 2Q22) 바른 값으로 바꾼다
                    v0 = [x for x in row[1:] if x]
                    if len(v0) < 2 or not any(r is not row and r[1:] == row[1:] for r in g["pts"]) and \
                            not any(l2 != lab and sorted(v0) == sorted(v for v in c2.values() if v) for l2, c2 in axes[ax].items()):
                        continue
                    for j in range(1, len(row)):
                        row[j] = None
                for j, v in hit.items():
                    row[j + 1] = int(v)
                got += 1
            if got:
                g["pts"].sort(key=lambda r: _lab_key(r[0]))
                n[ax, "빈 분기 이음"] += got
    if n:
        print("  미국 주석 자료(us_notes.json): " + " · ".join(f"{'지역' if a == 'geo' else '사업부'} {b} {c:,}" for (a, b), c in sorted(n.items()))
              + (f" · 지금 그림이 더 새것이라 안 바꾼 곳 {len(late)} {late[:10]}" if late else "") + (f" · 이미 있는 곳 {have[:12]}" if have else ""))


def _dual_same(a, b):
    """두 종목이 정말 같은 회사인가 — 통화가 같고, 겹치는 네 기간 넘게 매출이 2% 안(80% 이상)."""
    A, B = FIN_PK.get(a) or {}, FIN_PK.get(b) or {}
    if (A.get("cur") or "") != (B.get("cur") or ""):
        return False
    bv = {p[0]: p[1] for p in B.get("points") or [] if p[1]}
    pr = [(p[1], bv[p[0]]) for p in A.get("points") or [] if p[1] and bv.get(p[0])]
    return len(pr) >= 4 and sum(1 for x, y in pr if abs(x / y - 1) <= .02) >= .8 * len(pr)


def _dual_pics(a, b, pics):
    """같은 회사 두 종목(통화·매출이 같음)의 그림을 서로 메운다 — 짧은 쪽의 분기를 다 담은 더 긴 그림만. 손값 실적(fin)으로 두 쪽 실적 길이가
    같아지면 아래 규칙이 그림을 안 나눠 줘, 홍콩 니오가 33분기에서 24분기로 줄었다(12/24)."""
    if not _dual_same(a, b):
        return 0
    n = 0
    for G in pics:
        for x, y in ((a, b), (b, a)):
            gl, gs = G.get(x), G.get(y)
            if gl and (not gs or len(gl["pts"]) > len(gs["pts"]) and {r[0] for r in _live(gs)} <= {r[0] for r in _live(gl)}):
                G[y] = gl
                n += 1
    return n


def dual_fill(seg, geo, seg_now, ord_=None):
    """홍콩·미국에 같이 상장한 같은 회사(markets.HK_US_DUAL) — 이력이 긴 쪽으로 짧은 쪽을 메운다(회원님 12/18 비원 메디슨 6160).
    홍콩 쪽은 stockanalysis(위안으로 바꾼 값)라 4Q21 부터였고, 미국 ONC 는 SEC 원문(10-Q·달러) 1Q17 부터였다 — 같은 회사가 홍콩 탭에서만 짧았다.
      · 같은 통화: 겹치는 분기 매출이 2% 안에서 80% 이상 맞으면 짧은 쪽에 **없는 분기만** 더한다.
      · 다른 통화(한쪽이 환산 값): 겹치는 분기가 넷 이상이고 매출 비율이 모두 중앙값의 4% 안(환율 말고는 같은 숫자)일 때만
        긴 쪽 기록을 **통째로** 쓴다 — 한 차트에 두 통화를 섞지 않는다. 사업부·지역 그림도 같이 옮긴다(통화가 맞게).
    사업부·지역은 통화가 같아진 뒤, 긴 쪽 그림이 칸이 더 많으면 그것으로 바꾼다."""
    global _FX_Q
    try:
        _FX_Q = json.loads((HERE / "data" / "fx_q.json").read_text(encoding="utf-8")).get("rates") or {}
    except (OSError, ValueError):
        _FX_Q = {}
    n_fin, n_seg, n_opi, done = 0, 0, 0, []
    for a, b in HK_US_DUAL.items():
        A, B = FIN_PK.get(a), FIN_PK.get(b)
        if not A or not B or not A.get("points") or not B.get("points"):
            continue
        if A.get("freq") != B.get("freq"):
            continue
        if (A.get("cur") or "") == (B.get("cur") or ""):
            # 한쪽에만 영업이익이 있는 칸 — 겹치는 칸의 영업이익이 열에 여덟 넘게 1% 안(같은 정의)이고 그 칸 매출이 같으면 서로 메운다
            # (웨이보 3Q20·4Q20: 홍콩 F10 으로 먼저 이은 칸은 이익 정의가 달라 비어 있다. 바이두·빌리빌리는 거꾸로 미국 줄이 비었다, 12/24)
            for me, you in ((A, B), (B, A)):
                yo = {p[0]: p for p in you["points"] if p[1] and p[2] is not None}
                eq = [abs(p[2] / yo[p[0]][2] - 1) <= 0.01 for p in me["points"] if p[2] and (yo.get(p[0]) or (0, 0, 0))[2]]
                if len(eq) >= 4 and sum(eq) >= 0.8 * len(eq):
                    for p in me["points"]:
                        if p[2] is None and p[1] and p[0] in yo and abs(p[1] / yo[p[0]][1] - 1) <= 0.005:
                            p[2] = yo[p[0]][2]
                            n_opi += 1
        first = lambda R: min(lab_key(p[0]) for p in R["points"] if p[1])
        long_, short_ = (b, a) if first(B) < first(A) else (a, b)
        L, S = FIN_PK[long_], FIN_PK[short_]
        if first(L) >= first(S):
            n_seg += _dual_pics(a, b, [seg, geo] + ([ord_] if ord_ is not None else []))
            continue
        lv = {p[0]: p[1] for p in L["points"] if p[1]}
        pairs = [(p[1], lv[p[0]]) for p in S["points"] if p[1] and lv.get(p[0])]
        if len(pairs) < 4:
            continue
        same = (L.get("cur") or "") == (S.get("cur") or "")
        if same:
            ok = sum(1 for x, y in pairs if abs(x / y - 1) <= 0.02) / len(pairs) >= 0.8
        else:
            # 환산 값끼리는 그 분기 환율로 맞춰 본다(data/fx_q.json — 달러당 몇). 홍콩 쪽(stockanalysis)은 환산이 들쭉날쭉해
            # 같은 회사도 분기 환율과 ±7% 어긋났다(6160: 3Q23 6.74 · 실제 7.2). 모든 분기 12% 안 · 가운데 값 4% 안.
            fxr = (_FX_Q or {})
            def implied(lab):
                m = re.match(r"^([1-4])Q(\d\d)$", lab or "")
                if not m:
                    return None
                ym = f"20{m.group(2)}-{int(m.group(1)) * 3:02d}"
                u = lambda c: 1.0 if c == "USD" else (fxr.get(c) or {}).get(ym)
                a_, b_ = u(S.get("cur")), u(L.get("cur"))
                return a_ / b_ if a_ and b_ else None
            dev = []
            for p in S["points"]:
                if p[1] and lv.get(p[0]):
                    im = implied(p[0])
                    if im:
                        dev.append(p[1] / lv[p[0]] / im)
            dev.sort()
            ok = len(dev) >= 4 and abs(dev[len(dev) // 2] - 1) <= 0.04 and all(abs(d - 1) <= 0.12 for d in dev)
        if not ok:
            print(f"    같은 회사 짝 {a}·{b}: 겹치는 분기 매출이 안 맞아 안 메움")
            continue
        if same:
            have = {p[0] for p in S["points"]}
            add = [p for p in L["points"] if p[0] not in have]
            if not add:
                continue
            FIN_PK[short_] = dict(S, points=sorted(S["points"] + add, key=lambda p: lab_key(p[0])))
        else:
            FIN_PK[short_] = {k: v for k, v in L.items() if k not in ("eps",)}
        FIN_PK[short_]["dual"] = long_.split(":")[1]
        n_fin += 1
        done.append(f"{short_}←{long_}")
        for G in (seg, geo):
            gl, gs = G.get(long_), G.get(short_)
            if gl and (not same or not gs or len(gl.get("pts") or []) > len(gs.get("pts") or [])):
                G[short_] = gl
                n_seg += 1
            elif not same and gs:
                del G[short_]                       # 통화가 바뀐 실적에 옛 통화 그림을 남기지 않는다
        if not same and short_ in seg_now:
            del seg_now[short_]
        n_seg += _dual_pics(a, b, [seg, geo] + ([ord_] if ord_ is not None else []))
    print(f"  홍콩·미국 동시 상장 같은 회사: 실적 {n_fin}곳 · 사업부·지역 그림 {n_seg}개 · 빈 영업이익 {n_opi}칸 메움 — {' '.join(done)}")


def segop_out(seg, geo, on_screen):
    """사업부별 이익·이익률(payload 의 sop, 회원님 12/24) — 재료(손값 > 미국 > 일본 > 본토 제품별 매출총이익)를 모아 segop.build 에 넘긴다.
    이름·색은 다 만들어진 매출 그림(seg·geo)을 따라가므로 dual_fill 뒤에 부른다. 여기서 멈춰도 페이지는 만든다."""
    dual = {**HK_US_DUAL, **segop.TWINS}
    mate = {**dual, **{b: a for a, b in dual.items()}}

    def labels(k):                                # 실적 차트가 종료일마다 붙인 기간 이름. 짝의 실적을 빌려 쓰는 종목은 짝의 이름까지
        out = {}
        for x in ([mate[k]] if (FIN_PK.get(k) or {}).get("dual") and k in mate else []) + [k]:
            if FIN.get(x):
                out.update(pack_fin(FIN[x], x).get("_e2l") or {})
        return out
    raws = [segop.hand({k: hand_next_join(r) for k, r in seg_hand_raw().items()}), segop.auto("segop_us"), segop.auto("segop_jp", FIN), segop.auto("segop_cn")]
    nets, gps = ({k: {p["end"]: p[n] for p in v.get("points") or [] if p.get("end") and p.get(n) is not None} for k, v in FIN.items()} for n in ("ni", "gp"))
    got = segop.build(raws, FIN_PK, seg, labels, seg_ko, on_screen, dual.items(), _dual_same, FIN_DROP, geo, JP_OPI, nets, gps)
    segop.fix(fixcells.load(), got, seg, geo)
    segop.align(got, seg)
    segop.right(got, seg, geo, FIN_PK)
    segop.lend(got, seg, geo, FIN_PK)
    return got


def ann_siblings(ann, packed):
    """종류주(HEI.A·PBR.A·LEN.B)는 소스에 표가 없다 — 같은 회사의 다른 주식(HEI·PBR·LEN) 표를 같이 쓴다(회원님 12/12 "컨센 빈칸 다 채워").
    회사 숫자(매출·이익·시총)는 같은 회사라 그대로다. 형제가 둘 다 없으면(버크셔 A·B) 비워 둔다."""
    keys = {r[9] + ":" + r[1] for r in packed if r[9] == "us"}
    n = 0
    for k in keys:
        if k in ann or "." not in k:
            continue
        base = k.split(".")[0]
        sib = next((x for x in [base] + sorted(x for x in ann if x.split(".")[0] == base) if x in ann), None)
        if sib:
            ann[k] = dict(ann[sib], sib=sib.split(":")[1])
            n += 1
    print(f"  연간 표: 종류주에 형제 주식 표를 붙임 {n:,}곳")
    return ann


def ann_fallback(ann, packed, fcst):
    """연간 표 소스(stockanalysis)에 없는 일본 종목 — 우리가 가진 것으로 표를 세운다.

    회원님(10/29): 국제전기(6912)처럼 표가 아예 안 뜨는 회사가 있다. 직전 결산기 실적은
    **우리 분기 막대 네 개의 합**(결산기 끝 달까지 이어진 네 분기가 다 있을 때만), 당해는
    **회사 통기 예상**(결산단신 공시)이다. 차기·차차기 컨센서스·순이익은 없으므로 비워 둔다
    (PER 은 순이익이 없어 안 나온다 — 지어내지 않는다). 원화 환산은 caps.json 환율."""
    try:
        RATES = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8")).get("rates", {})
    except (ValueError, OSError):
        RATES = {}
    cap = {}
    for r in packed:
        k = r[9] + ":" + r[1]
        cap[k] = max(cap.get(k, 0), r[11] or 0)
    n = 0
    for k, G in fcst.items():
        if k in ann or not cap.get(k) or not G.get("end") or G.get("rev") is None:
            continue
        rec = FIN.get(k)
        if not rec:
            continue
        f = pack_fin(rec)
        rate = RATES.get(f.get("cur") or "JPY")
        if not rate:
            continue
        y, mo = int(G["end"][:4]) - 1, int(G["end"][5:7])
        prev_end = f"{y}-{mo:02d}"
        labs = []
        q, yy = (mo - 1) // 3 + 1, y
        for _ in range(4):
            labs.append(f"{q}Q{yy % 100:02d}")
            q, yy = (q - 1, yy) if q > 1 else (4, yy - 1)
        pts = {p[0]: p for p in f.get("points") or []}
        if not all(l in pts and pts[l][1] is not None for l in labs):
            continue
        rev = sum(pts[l][1] for l in labs)
        opi = sum(pts[l][2] for l in labs) if all(pts[l][2] is not None for l in labs) else None
        # 직전 결산기 순이익 = 네 분기 순이익의 합(넷 다 있을 때만) — 순이익이 없어 PER 이 안 나오던 것(회원님 12/3 노트 5243: "PER 왜 안 넣어 줬나")
        raw_ni = {p.get("label"): p.get("ni") for p in rec.get("points") or []}
        ni = sum(raw_ni[l] for l in labs) if all(raw_ni.get(l) is not None for l in labs) else None
        g_ni = G.get("ni")
        if g_ni is None and WIKI_FC_NI.get(k, ("",))[0] == G["end"]:
            g_ni = WIKI_FC_NI[k][1]
        ann[k] = {"y": [[prev_end + "-28", rev, opi, ni, None, 0],
                        [G["end"], G["rev"], G.get("opi"), g_ni, None, 1]],
                  "n": [None, None], "m": cap[k] * 1e9 * rate, "e": None, "p": None, "q": [], "b": [],
                  "k": KRW_NOW / rate, "ts": "", "own": 1}
        n += 1
    # 소스 표(stockanalysis)가 **실적만** 있고 추정 칸이 하나도 없는 일본 회사 — 회사 통기 예상을 당해 칸으로 넣는다
    # (회원님 12/12 "컨센 안 채워진 회사 다 채워". 가나모토 9678·PALTAC 같은 곳이 예상이 있는데도 실적 줄만 떴다 — 위 단계가 'k in ann' 이면 건너뛰었다).
    n_add = 0
    for k, G in fcst.items():
        A = ann.get(k)
        if not A or A.get("own") or not G.get("end") or G.get("rev") is None:
            continue
        ys = A.get("y") or []
        if any(r[5] == 1 for r in ys) or A.get("b"):
            continue
        last_end = max((r[0] for r in ys), default="")
        if G["end"][:7] <= last_end[:7]:
            continue                                   # 예상 결산기가 이미 실적으로 나왔다 — 지난 예상
        g_ni = G.get("ni")
        if g_ni is None and WIKI_FC_NI.get(k, ("",))[0] == G["end"]:
            g_ni = WIKI_FC_NI[k][1]
        A["y"] = ys + [[G["end"], G["rev"], G.get("opi"), g_ni, None, 1]]
        A["gd"] = 1                                    # 당해 칸 = 회사 예상(컨센서스 아님)
        n_add += 1
    print(f"  연간 표: 실적만 있던 일본 종목에 회사 예상을 당해 칸으로 {n_add:,}곳")
    # 회사 예상도 컨센서스도 없는 회사(재팬 티슈엔지니어링 7774 등) — 직전 결산기 실적만으로라도 표를 세운다.
    # 결산 달은 캘린더 줄의 결산기 표기(「3월 결산」)에서. 회원님(10/30): "왜 저 표는 안 그려주는 거야?"
    fy_mon, hk_rank = {}, {}
    for r in packed:
        # 한국 줄의 결산기 칸은 '2025년 9월 분기 · 잠정실적'(분기 끝 달)이다 — 결산 달은 사업보고서 줄에서만 읽는다
        if r[9] == "kr" and "사업보고서" not in (r[3] or ""):
            continue
        k = r[9] + ":" + r[1]
        m = re.search(r"(\d{1,2})\s*월", r[3] or "")
        # 홍콩 줄의 기간 칸은 그 공시의 기간 끝 달이다(「2026년 6월 반기」·「2025년 12월 연간」) — 결산 달은 연간 줄에서 읽는다.
        # 예전엔 줄마다 덮어써 마지막 줄(반기)의 6월이 결산 달이 됐다 → 우시앱텍·CATL 등 12월 결산 수백 곳이 「26.06」 결산(실은 최근 네 분기 합)으로 떴다(회원님 12/21).
        # 연간 줄이 없으면 반기 끝 달 + 6, 9개월 누계 끝 달 + 3. 달 없이 「2025년 연간·반기」면 달력 해(12월). 1분기·3분기 같은 분기 줄은 안 쓴다.
        if r[9] == "hk":
            t = r[3] or ""
            for rank, word, add in ((0, "연간", 0), (1, "반기", 6), (2, "9개월", 3)):
                if word in t:
                    v = (int(m.group(1)) + add - 1) % 12 + 1 if m else 12
                    if rank <= hk_rank.get(k, 9):
                        fy_mon[k], hk_rank[k] = v, rank
                    break
            continue
        if not m:
            continue
        fy_mon[k] = int(m.group(1))
    n2 = 0
    for k, mo in fy_mon.items():
        if k in ann or not cap.get(k) or k.startswith("us:"):
            continue
        rec = FIN.get(k)
        if not rec:
            continue
        f = pack_fin(rec)
        # 홍콩은 반기만 내는 회사가 많다 — 반기 둘의 합이 한 해다. 예전엔 소스가 반으로 가른 가짜 분기 네 칸이 다 있는 7곳만 표가 떴다(12/24).
        # 다른 출처(stockanalysis 연간)가 있는 284곳에서 대 보니 280곳이 1% 안으로 같다.
        half = None
        if k.startswith("hk:"):
            hp = fold_fake_quarters(dedup_points(rec.get("points") or []))
            if half_yearly(hp):
                half = {p["end"][:7]: p for p in join_quarters(hp) if p.get("end") and p.get("rev") is not None}
        if half is None and f.get("freq") != "Q":
            continue
        rate = RATES.get(f.get("cur") or ("JPY" if k.startswith("jp:") else "HKD"))
        if not rate:
            continue
        pts = {p[0]: p for p in f.get("points") or []}
        last = (f.get("points") or [[None]])[-1][0]
        for y in range(date.today().year, date.today().year - 2, -1):
            if half is not None:
                two = [half.get(f"{y - (mo <= 6)}-{(mo + 5) % 12 + 1:02d}"), half.get(f"{y}-{mo:02d}")]
                if all(two):
                    break
                continue
            q = (mo - 1) // 3 + 1
            labs, qq, yy = [], q, y
            for _ in range(4):
                labs.append(f"{qq}Q{yy % 100:02d}")
                qq, yy = (qq - 1, yy) if qq > 1 else (4, yy - 1)
            if all(l in pts and pts[l][1] is not None for l in labs):
                break
        else:
            continue
        if half is not None:
            rev, opi, ni = (sum(p[c] for p in two) if all(p.get(c) is not None for p in two) else None for c in ("rev", "opi", "ni"))
        else:
            rev = sum(pts[l][1] for l in labs)
            opi = sum(pts[l][2] for l in labs) if all(pts[l][2] is not None for l in labs) else None
            # 순이익도 네 분기 합(넷 다 있을 때만) — 없으면 PER 이 늘 빈칸이었다(회원님 12/21 우시앱텍)
            raw_ni = {p.get("label"): p.get("ni") for p in rec.get("points") or []}
            ni = sum(raw_ni[l] for l in labs) if all(raw_ni.get(l) is not None for l in labs) else None
        ann[k] = {"y": [[f"{y}-{mo:02d}-28", rev, opi, ni, None, 0]],
                  "n": [None, None], "m": cap[k] * 1e9 * rate, "e": None, "p": None, "q": [], "b": [],
                  "k": KRW_NOW / rate, "ts": "", "own": 1}
        n2 += 1
    print(f"  연간 표: 소스 {len(ann) - n - n2:,} + 우리 자료(예상 있음) {n:,} + 실적만 {n2:,}")
    return ann



def ann_yahoo(ann, packed):
    """stockanalysis 컨센서스도 BI 추정도 없는 홍콩·일본·유럽 회사의 당해·차기 칸 — 야후 연간 추정(0y·+1y).

    회원님 12/21 우시앱텍: "이거 왜이래" — 직전년도만 있고 당해·차기·순이익·PER 이 다 비어 있었다.
    data/nq_cons_auto.json 의 "y"(scrape_cons_q.py, cons.yml). 매출은 그대로. 영업이익 추정은 야후에 없어 비운다(지어내지 않는다).
    (순이익 = 추정 EPS × 주식 수 — 아래 shares 참고.)
    붙이는 조건: 재무 통화가 같고, 결산 달이 맞고(±1달), 직전년도 실적 바로 다음 해(당해)·그다음 해(차기)이고,
    당해 매출이 직전년도의 0.5~2.5배일 때만."""
    try:
        Y = json.loads((HERE / "data" / "nq_cons_auto.json").read_text(encoding="utf-8")).get("stocks", {})
    except (OSError, ValueError):
        return ann
    mo = lambda d: int(d[:4]) * 12 + int(d[5:7])
    CAP_USD = {}
    for r in packed:
        kk = r[9] + ":" + r[1]
        CAP_USD[kk] = max(CAP_USD.get(kk, 0), r[11] or 0)
    n = 0
    for k, A in ann.items():
        c = Y.get(k)
        if not c or not c.get("y") or k.split(":")[0] not in ("hk", "jp", "eu") or A.get("b"):
            continue
        rec = FIN.get(k)
        cur = (rec or {}).get("cur") or {"jp": "JPY", "hk": "HKD"}.get(k.split(":")[0])
        if not cur or c.get("cur") != cur:
            continue
        ys = A.get("y") or []
        act = [r for r in ys if not r[5]]
        if not act or any(r[5] for r in ys):
            continue
        a = act[-1]
        got = []
        base = None                                    # 당해 0y 의 작년 EPS(= 직전년도 EPS)
        for x in sorted(c["y"], key=lambda x: x["end"]):
            off = mo(x["end"]) - mo(a[0])
            if 11 <= off <= 13:
                if x.get("rev") and a[1] and not (0.5 <= x["rev"] / a[1] <= 2.5):
                    break                              # 크기가 안 맞는다 — 다른 기준·다른 회사
                base = x.get("ago")
                got.append((1, x))
            elif 23 <= off <= 25 and got:
                got.append((2, x))
        if not got:
            continue
        # 순이익 = 추정 EPS × 주식 수(시총 ÷ 주가 — 우시앱텍처럼 A·H 둘 다 상장이면 시총이 전체 주식이다).
        # 처음엔 '직전년도 순이익 × EPS 비율'로 했는데, 직전년도 순이익에 매각 이익이 들고 야후 EPS 는 그걸 뺀 기준이라
        # 우시앱텍 26년 순이익이 310억 위안(컨센 약 250억)으로 부풀었다(12/21). 작년 EPS × 주식 수가 우리 직전년도 순이익의
        # 0.5~2배 밖이면(주식 수·통화가 어긋난 것) 순이익을 비운다.
        shares = None
        cap_usd = CAP_USD.get(k)
        if c.get("mc") and c.get("px"):              # 야후 한 응답 안의 시총 ÷ 주가(같은 순간) — 먼저
            shares = c["mc"] / c["px"]
        elif cap_usd and c.get("px") and RATES_NOW.get(c.get("pcur")):
            shares = cap_usd * 1e9 * RATES_NOW[c["pcur"]] / c["px"]
            if not (base and a[3] and 0.5 <= base * shares / a[3] <= 2):
                shares = None

        def ni_of(x):
            return x["eps"] * shares if shares and x.get("eps") is not None else None
        for off, x in got:
            if off == 1:
                ys.append([x["end"], x.get("rev"), None, ni_of(x), None, 1])
            else:
                A["b"] = [[int(x["end"][:4]), x.get("rev"), None, ni_of(x)]]
        A["y"], A["yh"] = ys, 1
        n += 1
    print(f"  연간 표: 야후 연간 추정으로 당해·차기를 채움 {n:,}곳")
    return ann


def apply_jp_times(packed):
    """일본 앞일에 **회사가 정한 발표 예정 시각**을 얹는다(11/19 회원님: "일본도 정확히 언제인지").
    JPX 목록은 날짜만 줘서 전부 「15:00경」이었다. scrape_jp_time.py 가 트레이더스웹에서 받은 시각을
    아직 실제 공시가 없는 줄(정확도 0)에만 얹고 정확도를 2(회사 예정 시각)로 둔다 — 실제 공시 시각(1)은
    늘 이것을 이긴다. 시각 미정(「-」)인 회사는 그대로 「15:00경」이다.
    예정일이 바뀐 회사: 트레이더스웹에 시각까지 정해진 줄이 하나뿐이고 우리 줄이 아직 오지 않은 날이면
    그 날짜로 옮긴다(한 달 안에서만)."""
    path = HERE / "data" / "times_jp.json"
    if not path.exists():
        return
    try:
        t = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"  ! {path.name} 읽기 실패: {e}")
        return
    today = (datetime.now(timezone.utc) + timedelta(hours=9)).date().isoformat()
    by = {}
    for r in t.get("rows", []):
        by.setdefault(r["code"], []).append(r)
    put = moved = 0
    for p in packed:
        if p[9] != "jp" or p[14] or p[0] < today:
            continue
        cs = by.get(p[1]) or []
        hit = next((r for r in cs if r["date"] == p[0]), None)
        if not hit:
            timed = [r for r in cs if r["time"] and r["date"] >= today
                     and abs((date.fromisoformat(r["date"]) - date.fromisoformat(p[0])).days) <= 31]
            if len(timed) == 1:
                hit = timed[0]
                p[0] = p[12] = hit["date"]
                moved += 1
        if hit and hit["time"]:
            p[12], p[13], p[14] = hit["date"], hit["time"], 2          # JST = KST
            put += 1
    print(f"  일본 회사 예정 시각: {put:,}줄에 얹음 (날짜 옮김 {moved}) · {t.get('fetched', '')}")

def build():
    data = {m: load(m) for m in MARKET_ORDER}
    have = [m for m in MARKET_ORDER if data[m]]
    if not have:
        raise SystemExit("data/ 에 수집 결과가 하나도 없습니다. scrape*.py 를 먼저 돌리세요.")

    packed, ok_days, sources, mkt_meta = [], {}, [], []
    for m in MARKET_ORDER:
        raw = data[m]
        cfg = MARKETS[m]
        rows = raw["rows"] if raw else []
        rows, n_out = drop_banks_reits(m, rows)
        if n_out:
            print(f"  {m}: 제외 규칙(은행·리츠·업종·영구 제외·홍콩 소형) 합계 {n_out:,}종목 뺌")
        if m == "hk":
            # 실적 발표가 아니라 '설명회·컨퍼런스콜 개최 안내'인 공시 — 실제 실적 공시보다 며칠 앞서 와서 같은 분기가 두 날짜에 섰다(11/04 평안보험 10/20·10/28)
            n0 = len(rows)
            rows = [r for r in rows if not HK_NOT_RESULT.search(r.get("fy") or "")]
            if len(rows) < n0:
                print(f"  hk: 설명회·콜 안내 공시 {n0 - len(rows):,}건 뺌")
        got = [pack_jp(r) if m == "jp" else pack_kr(r) if m == "kr" else pack_eu(r) if m == "eu" else pack_en(r, m) for r in rows]
        if m == "us":
            got = drop_reported(dedupe_moved(got))
        packed += got
        ok_days[m] = raw["ok_days"] if raw else []
        if raw:
            sources.append({
                "mkt": m, "name": raw.get("source", ""),
                "url": raw.get("source_url", ""), "count": len(rows),
                "range": ([ok_days[m][0], ok_days[m][-1]] if ok_days[m] else []),
            })
        mkt_meta.append({
            "id": m, "ko": cfg["ko"], "accent": cfg["accent"],   # 국기는 CSS(.fl-*)로 그린다
            "count": len(rows), "note": cfg["note"], "scraper": cfg["scraper"],
            "has": bool(raw),
        })

    # 한 날짜 안에서는 시장 순 -> 시총 큰 순 -> 코드 순.
    # 시총은 미국만 있어서 나머지 시장은 자연히 코드 순으로 남는다.
    # 하루 700건씩 쏟아지는 미국에서 앞 12개만 펼쳐 보일 때 큰 게 먼저 오게 하려는 것.
    # **한 회사에 시총은 하나.** 미국 시총은 나스닥 캘린더가 줄마다 그 날 받아 온 값이라 분기 줄마다 달랐다 —
    # 상세창 위(이번 분기 줄)와 연간 표(가장 큰 줄)가 2.63조 달러와 4,145조 원으로 갈렸다(회원님 11/01).
    # 오늘에 가장 가까운 줄(가장 최근에 받은 값)의 시총으로 그 회사의 모든 줄을 맞춘다.
    best = {}
    for p in packed:
        if not p[11]:
            continue
        k = p[9] + ":" + p[1]
        d = abs((date.fromisoformat(p[0]) - (datetime.now(timezone.utc) + timedelta(hours=9)).date()).days)
        if k not in best or d < best[k][0]:
            best[k] = (d, p[11])
    for p in packed:
        b = best.get(p[9] + ":" + p[1])
        if b:
            p[11] = b[1]
    apply_jp_times(packed)
    order = {m: i for i, m in enumerate(MARKET_ORDER)}
    packed.sort(key=lambda p: (p[0], order[p[9]], -p[11], p[1]))

    notable = {}
    for m in MARKET_ORDER:
        for code, v in DICTS[m].NOTABLE.items():
            notable[m + ":" + code] = list(v)

    monthly = load_monthly(packed)
    monthly_nums = load_monthly_nums(monthly)
    monthly, monthly_nums = apply_reviewed_monthly(monthly, monthly_nums)
    if os.environ.get("MON_DUMP"):              # 원장 갱신용 — 원장을 얹기 전 화면 계열(손으로 원장을 다시 뜰 때 대조에 쓴다)
        Path(os.environ["MON_DUMP"]).write_text(json.dumps(
            {c: {"scope": n.get("scope"), "base": n.get("base"), "m": {r[0]: r[2] for r in n.get("m", []) if r[2] is not None}}
             for c, n in monthly_nums.items()}, ensure_ascii=False), encoding="utf-8")
    monthly, monthly_nums = apply_series_match(monthly, monthly_nums)
    monthly, monthly_nums = apply_ledger_fill(monthly, monthly_nums)
    monthly, monthly_nums = apply_monthly_fix(monthly, monthly_nums)
    monthly_nums = apply_monthly_old(monthly_nums)
    monthly_nums = extend_kr_months(monthly, monthly_nums)
    monthly_nums = extend_ov_months(monthly_nums)
    # 리츠·은행 등(markets.excluded)은 월매출 화면 밖 — 투자법인의 월차는 임대·호텔 가동 지표다(11/04 8963·8985)
    nm_of = {r[2]: r[4] for r in monthly}
    for c in [c for c in monthly_nums if excluded("jp", nm_of.get(c, "") or (monthly_nums[c].get("name") or ""))]:
        monthly_nums.pop(c, None)
    # 회원님이 영원히 빼라고 한 회사(data/blocked.json)는 월매출 목록·카드에서도 뺀다 — 달력에서만 빠지고 월매출에 남았다(12/17 아스쿨 2678)
    _bl = [c for c in {r[2] for r in monthly} | set(monthly_nums) if blocked("jp", c) or blocked("kr", c)]
    if _bl:
        monthly = [r for r in monthly if r[2] not in _bl]
        for c in _bl:
            monthly_nums.pop(c, None)
        print(f"  월매출: 영구 제외 회사 {len(_bl)}곳 뺌 — {' '.join(sorted(_bl))}")
    # 마지막 거름 — 손으로 대조한 표·월차 원장 보충까지 합친 뒤에도 마지막 달이 가장 새 달보다 석 달 넘게 뒤면 카드를 안 낸다(11/04)
    stale = [c for c, v in monthly_nums.items() if v.get("m") and NEWEST_MON and _mon_key(max(r[0] for r in v["m"])) < NEWEST_MON - 3]
    for c in stale:
        monthly_nums.pop(c, None)
    if stale:
        print(f"  월매출: 석 달 넘게 끊긴 카드 {len(stale)}곳 뺌 — {' '.join(stale[:12])}")
    per_day = Counter(p[0] for p in packed)
    notable_hits = sum(1 for p in packed if p[9] + ":" + p[1] in notable)
    all_ok = sorted({d for m in ok_days for d in ok_days[m]})

    # 데이터가 있는 주만 네비게이션에 노출한다.
    # 한국 시간으로 보면 미국 장후 발표가 다음 날로 밀리므로, 그 날짜도 포함한다.
    kdays = {p[12] for p in packed if p[12]}
    weeks = sorted({monday_of(date.fromisoformat(d)).isoformat()
                    for d in set(all_ok) | kdays})

    # **러너는 UTC 다.** date.today() 를 그대로 쓰면 한국 시각 0시~9시 사이에
    # 만들어진 페이지의 '오늘'이 어제가 된다. 화면 쪽에서 브라우저 날짜로 다시
    # 정하지만(D.today), 여기 값도 맞춰 둔다 — 자바스크립트가 막힌 자리에서도
    # 하루 어긋난 페이지가 나가면 안 된다.
    today = (datetime.now(timezone.utc) + timedelta(hours=9)).date().isoformat()
    default_week = monday_of(date.fromisoformat(today)).isoformat()
    if default_week not in weeks and weeks:
        default_week = min(weeks, key=lambda w: abs(
            (date.fromisoformat(w) - date.fromisoformat(today)).days))

    # 시장별 시총 수집률 (종목 단위로 센다 — 한 종목이 여러 날 나올 수 있다)
    cap_cover = {}
    for m in MARKET_ORDER:
        codes = {p[1]: p[11] for p in packed if p[9] == m}
        if codes:
            cap_cover[m] = round(sum(1 for v in codes.values() if v) / len(codes), 4)

    # 사업부별 매출은 총매출과 대본 뒤에 싣는다. 두 배로 부푼 종목은 조용히
    # 지우지 않고 몇 종목을 뺐는지 수집 기록에 적는다.
    on_screen = {p[9] + ":" + p[1] for p in packed}
    # **상장은 했는데 실적 발표일이 아직 없는 미국 회사**(회원님 12/1 — 앤트로픽이 어디에도 없었다). 달력 줄은 만들지 않는다
    # (없는 발표일을 지어 넣지 않는다). 검색·상세창에만 올리고, 나스닥이 날짜를 주면 평소 길로 들어와 여기서는 빠진다.
    # 행 모양은 달력 줄과 같되 날짜·분기·시각이 비어 있다. 판별은 markets.us_listed_only.
    have_us = {p[1] for p in packed if p[9] == "us"}
    nodate, nodate_skip = [], []
    for r in us_listed_only():
        c = r["code"]
        if c in have_us:
            continue
        cur = DICTS["us"].NOTABLE.get(c)
        # **과거 실적이 없는 회사는 싣지 않는다**(회원님 12/2: "과거 실적이 없는 회사는 의미가 없다, 분석도 못 하고 — 앤트로픽 같은
        # 중요한 회사 제외"). 분기 넷(반기 둘) 이상 실렸거나 주목종목(NOTABLE)일 때만. 수집은 계속하므로 실적이 쌓이면 저절로 뜬다.
        if not cur and c not in US_LISTED_KEEP and not has_history("us:" + c):
            nodate_skip.append(c)
            continue
        ko = hand_ko("us", c, cur[0] if cur else getattr(DICTS["us"], "NAMES", {}).get(c, "")) or ai_ko("us", c, r["name"])
        sec = r["sector"] or SECTORS.get("us:" + c, "")
        nodate.append(["", c, ko or r["name"], "", "", US_SECTOR_KO.get(sec, sec), "", r["name"], 2, "us", "", r["cap"], "", "", 0])
    # 한국 — 발표 줄이 아직 없는 회사도 검색·상세창·비교 탭에는 나온다(위 미국 nodate 와 같은 길). 목록은 earnings_kr.json companies.
    have_kr = {p[1] for p in packed if p[9] == "kr"}
    kr_nodate = 0
    for c, v in companies_kr.COMPANIES.items():
        if c in have_kr or "kr:" + c in OUT_KEYS or excluded("kr", v.get("name", ""), v.get("sector", "")) or blocked("kr", c):
            continue
        nodate.append(["", c, v.get("name") or c, "", "", v.get("sector", ""), MARKET_KO.get(v.get("mkt", ""), v.get("mkt", "")),
                       v.get("name") or "", 2, "kr", "", CAPS.get("kr:" + c, 0), "", "", 0])
        kr_nodate += 1
    if companies_kr.COMPANIES:
        print(f"  한국: 회사 {len(companies_kr.COMPANIES):,}곳 · 발표 줄 있는 회사 {len(have_kr):,} · 줄 없이 검색·상세창에만 {kr_nodate:,}"
              + (f" · 시총은 earnings_kr.json 의 cap_krw 로 {KR_CAP_FALLBACK:,}곳(야후 시총 없음)" if KR_CAP_FALLBACK else ""))
    # 유럽 — 다음 발표일이 아직 안 잡힌 회사도 검색·상세창·비교 탭에는 나온다(한국과 같은 길)
    have_eu = {p[1] for p in packed if p[9] == "eu"}
    eu_nodate = 0
    for c, v in companies_eu.COMPANIES.items():
        if c in have_eu or "eu:" + c in OUT_KEYS or "eu:" + c not in FIN:
            continue
        nodate.append(["", c, v["name"], "", "", v["sector"], "", v["en"], 2, "eu", "", CAPS.get("eu:" + c, 0), "", "", 0])
        eu_nodate += 1
    print(f"  유럽: 회사 {len(companies_eu.COMPANIES):,}곳 · 실적 실린 회사 {sum(('eu:' + c) in FIN for c in companies_eu.COMPANIES):,}"
          f" · 예정일 줄 {len(have_eu):,} · 줄 없이 검색·상세창에만 {eu_nodate:,} · 시총 {EU_CAP_FALLBACK:,}곳")
    on_screen |= {p[9] + ":" + p[1] for p in nodate}
    print(f"  상장은 했는데 실적 발표일이 없는 미국 회사(검색·상세창에만): {len(nodate):,}곳"
          + (" — " + " ".join(p[1] for p in nodate[:12]) if nodate else "")
          + f" · 과거 실적이 없어 안 실은 곳 {len(nodate_skip):,}" + (" — " + " ".join(nodate_skip[:20]) if nodate_skip else ""))
    global FIN_PK
    FIN_PK = {s: pack_fin(rec, s) for s, rec in FIN.items()
              if (rec.get("points") or rec.get("eps")) and s in on_screen}
    print(f"  반을 갈라 만든 가짜 분기 → 반기로: {FAKE_Q[0]}곳")
    _fin_cells()
    _fin_from_seg_ai()
    _gp_late()
    attach_nq()
    attach_mg()
    names_of = {}
    for p in packed + nodate:
        names_of.setdefault(p[9] + ":" + p[1], set()).update([p[2], p[7]])
    seg, tossed = {}, []
    for s, rec in SEG.items():
        if s not in on_screen:
            continue
        got = pack_seg(rec, FIN.get(s), hand_labs(s, "seg"))
        if got and FPI_UV.get(s):                                    # 검산 안 된 분기의 이름(화면이 '?' 를 단다)
            shown = {r[0] for r in got["pts"]}
            uvl = sorted({lab for lab, _rv in seg_align([[d_] for d_ in FPI_UV[s]], FIN.get(s))} & shown)
            if uvl:
                got["uv"] = uvl
        if got:
            if s in AI_SEG_REC:
                ai_post_fill(got, AI_SEG_REC[s], FIN.get(s))
            seg[s] = got
        else:
            tossed.append(s.split(":")[-1])
    # 한국 사업부 — DART 영업부문 주석을 MCP 로 한 번 받은 것(data/segments_kr.json, kr_pack.py · 회원님 12/9)
    KR_SEG = _read_stocks("segments_kr.json").get("stocks") or {}
    KR_SEG.update(eu_seg_hand())   # 유럽 — 회사 IR 에서 손으로 모은 사업부·지역(data/eu_seg/<코드>.json · 회원님 12/9)
    # 수집기가 빵꾸 낸 회사를 공시 원문으로 통째로 채운 것(data/seg_hand/<시장_코드>.json · 스시 체인, 회원님 12/9).
    # 손 값이 이기고, 손 값 마지막 분기보다 **뒤** 분기는 수집기 값을 같은 이름 칸에 이어 붙인다(새 분기는 저절로 들어오게).
    SEG_HAND_KEYS = set()
    SEG_TAIL_CUT, SEG_TAIL_NEW = [], []
    SEG_HAND_AX = {}     # 열쇠 -> 손값 파일에 든 축({"seg", "geo"}) — 같은 그림 두 벌일 때 손으로 옮긴 쪽을 남긴다
    for k_, v_ in eu_seg_hand("seg_hand", "").items():
        SEG_HAND_AX[k_] = {a_ for a_ in ("seg", "geo") if v_.get(a_)}
        if v_.get("seg"):              # 지역·수주·실적만 든 손값 파일(12/24)은 '손값 사업부' 가 아니다
            SEG_HAND_KEYS.add(k_)
        for ax_ in ("seg", "geo"):
            h_ = v_.get(ax_)
            if not h_:
                continue
            old_ = (seg if ax_ == "seg" else {}).get(k_) or (KR_SEG.get(k_) or {}).get(ax_) or {}
            n0_ = len(h_["names"])
            cut_ = _tail_join(h_, old_, _lab_key(h_["pts"][-1][0]), {p_[0]: p_[1] for p_ in (FIN_PK.get(k_) or {}).get("points") or [] if p_[1] and p_[1] > 0},
                              "사업부" if ax_ == "seg" else "지역", FIN_DROP.get(k_, ()), k_[:3] == "hk:")
            SEG_TAIL_CUT += [f"{k_} {lab_}" for lab_ in cut_]
            if len(h_["names"]) > n0_:
                SEG_TAIL_NEW.append(f"{k_} {'·'.join(h_['names'][n0_:])}")
        KR_SEG[k_] = v_
    REGION_WAS = {}      # 손값 사업부가 들어오며 자리를 내준 지역 그림(수집기가 지역을 사업부 자리에 넣어 둔 회사) — 지역 그림이 없으면 거기로 보낸다
    if SEG_TAIL_CUT:
        print(f"  손 값 사업부 뒤에 안 이은 수집기 칸(이름이 안 맞아 반 토막이 남): {len(SEG_TAIL_CUT)}칸 {' · '.join(SEG_TAIL_CUT[:12])}")
    if SEG_TAIL_NEW:
        print(f"  손 값 사업부 뒤에 새 나눔을 줄째 이음: {len(SEG_TAIL_NEW)}곳 {' | '.join(SEG_TAIL_NEW[:16])}")
    for k_, v_ in KR_SEG.items():
        if k_ in on_screen and (v_.get("seg") or {}).get("pts"):
            if k_ in SEG_HAND_KEYS and _is_region(seg.get(k_)) and not _is_region(v_["seg"]):
                rv_ = {p_[0]: p_[1] for p_ in (FIN_PK.get(k_) or {}).get("points") or [] if p_[1]}
                fit_ = [r_ for r_ in _live(seg[k_]) if rv_.get(r_[0]) and .97 <= sum(x_ for x_ in r_[1:] if x_) / rv_[r_[0]] <= 1.03]
                if len(fit_) >= 4:
                    REGION_WAS[k_] = {"names": seg[k_]["names"], "pts": fit_, "ax": "지역"}
            side_ = _half_side(seg.get(k_), v_["seg"], k_) if k_ in SEG_HAND_KEYS and not v_["seg"].get("h") else None
            seg[k_] = {"names": v_["seg"]["names"], "pts": v_["seg"]["pts"]}
            if side_:
                seg[k_]["h"] = side_
            if v_["seg"].get("one"):
                seg[k_]["one"] = 1
            if v_["seg"].get("marks"):
                seg[k_]["marks"] = v_["seg"]["marks"]
            if v_["seg"].get("yoyo"):
                seg[k_]["yoyo"] = v_["seg"]["yoyo"]
            if v_["seg"].get("ci"):
                seg[k_]["ci"] = v_["seg"]["ci"]
            if v_["seg"].get("h"):                   # 반기 긴 그림(분기 그림보다 옛 해 — 우시앱텍 1H18~, 12/17)
                seg[k_]["h"] = v_["seg"]["h"]
    # 수집기가 틀리게 잡은 칸을 IR 원문 숫자로 갈아끼운다(data/seg_hand_cells.json — 리크루트 4Q24, 12/9)
    for k_, v_ in (_read_stocks("seg_hand_cells.json").get("stocks") or {}).items():
        g_ = seg.get(k_)
        if not g_:
            continue
        for lab_, cells_ in (v_.get("cells") or {}).items():
            row_ = next((r_ for r_ in g_["pts"] if r_[0] == lab_), None)
            if row_ is None:  # 수집기가 아예 못 잡은 분기(게임스탑 4분기 — 10-K 연간에서 뺀 값)는 줄을 새로 넣는다
                row_ = [lab_] + [None] * len(g_["names"])
                g_["pts"].append(row_)
                g_["pts"].sort(key=lambda r_: (int(r_[0][2:]), int(r_[0][0])))
            for nm_, val_ in cells_.items():
                if nm_ in g_["names"]:
                    row_[g_["names"].index(nm_) + 1] = val_
        # 손 보정으로 통째로 빈 줄(옛 구분)은 이름째 뺀다
        keep_ = [j_ for j_ in range(len(g_["names"])) if any(r_[j_ + 1] is not None for r_ in g_["pts"])]
        if len(keep_) < len(g_["names"]):
            g_["names"] = [g_["names"][j_] for j_ in keep_]
            g_["pts"] = [[r_[0]] + [r_[j_ + 1] for j_ in keep_] for r_ in g_["pts"]]
    print(f"  AI 값을 화면에서 빈 분기에 넣음: {AI_POST[0]:,}칸 · {AI_POST[1]:,}곳")
    print(f"  부문 한 칸만 몇 배로 튄 것(연간·누계가 분기 칸에): 고침 {SEG_FIXED['fixed']:,} · 뺌 {SEG_FIXED['dropped']:,}")
    print(f"  한 부문만 빈 칸을 '총매출 − 나머지 부문'으로 채움: {SEG_RESID[0]:,}칸")
    print(f"  한 축에 나눔이 둘 겹친 회사에서 총매출과 맞는 나눔만 남김: {SEG_PART[0]:,}곳")
    print(f"  거의 같은 값으로 나란히 실리는 두 줄을 한 줄로: {SEG_COLDUP[0]:,}곳")
    print(f"  한 분기에 같은 부문이 두 번(이름 두 개)·소계가 섞인 칸을 걷어냄: {SEG_ROWDUP[0]:,}칸")
    print(f"  총매출이 틀려(부문 합의 2.5배 넘게 작고 널뜀) 총매출 대조를 건너뛴 회사: {SEG_BADREV[0]:,}곳")
    geo_out, ord_out = {}, {}
    GEO_TAIL = [[], []]
    for s_, rec in GEO.items():
        if s_ in on_screen:
            got = pack_seg(rec, FIN.get(s_), hand_labs(s_, "geo"))
            if got:
                got["ax"] = "지역"
                geo_out[s_] = got
    for s_, rec in ORD.items():
        if s_ in on_screen:
            got = pack_ord(rec, FIN.get(s_), (FIN_PK.get(s_) or {}).get("freq") if s_ in ORD_READ else None)
            if got:
                ord_out[s_] = got
    for k_, v_ in KR_SEG.items():
        if k_ in on_screen and (v_.get("geo") or {}).get("pts"):
            auto_ = geo_out.get(k_) if k_ in SEG_HAND_AX else None
            if auto_:   # 손 지역값 뒤 분기는 수집기 지역값을 이어 붙인다(3D매트릭스 12/10)
                n0_ = len(v_["geo"]["names"])
                cut_ = _tail_join(v_["geo"], auto_, _lab_key(v_["geo"]["pts"][-1][0]), {p_[0]: p_[1] for p_ in (FIN_PK.get(k_) or {}).get("points") or [] if p_[1] and p_[1] > 0}, "지역", (), k_[:3] == "hk:")
                GEO_TAIL[0] += [f"{k_} {lab_}" for lab_ in cut_]
                if len(v_["geo"]["names"]) > n0_:
                    GEO_TAIL[1].append(f"{k_} {'·'.join(v_['geo']['names'][n0_:])}")
            pts_ = [list(r_) for r_ in v_["geo"]["pts"]]
            side_ = _half_side(auto_, v_["geo"], k_ + "/geo") if auto_ and not v_.get("geo2") else None
            if side_:
                v_["geo2"] = dict(side_, ax="반기 지역", marks=[m_ for m_ in side_["marks"] if m_[1]])
            geo_out[k_] = {"names": v_["geo"]["names"], "pts": pts_, "ax": "지역"}
            for f_ in ("ci", "marks"):   # 색 번호 · 공시 기준 바뀐 자리 점선(실리콘투 12/14)
                if v_["geo"].get(f_):
                    geo_out[k_][f_] = v_["geo"][f_]
    print(f"  손 값 지역 뒤에 새 나눔을 줄째 이음: {len(GEO_TAIL[1])}곳 {' | '.join(GEO_TAIL[1][:16])} · 반 토막이 나 안 이은 칸 {len(GEO_TAIL[0])} {' · '.join(GEO_TAIL[0][:12])}")
    if HALF_KEPT:
        print(f"  손값 분기 그림 아래에 남긴 반기 그림(더 자세한 나눔): {len(HALF_KEPT)}곳 {HALF_KEPT[:12]}")
    moved_ = [k_ for k_, g_ in REGION_WAS.items() if k_ not in geo_out and not _weak_pic(g_, k_)]
    geo_out.update({k_: REGION_WAS[k_] for k_ in moved_})
    if moved_:
        print(f"  손값 사업부가 들어와 지역 자리로 옮긴 지역 그림: {len(moved_)}곳 {moved_[:12]}")
    try:
        us_notes_fill(seg, geo_out, SEG_HAND_AX, on_screen)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 미국 주석 자료 붙이기 실패: {e!r}")
    # 한국 수주 — DART 정기보고서 「수주상황」 표의 수주잔고(data/kr_raw/seg 의 ord · 삼성바이오로직스 등, 12/17). 시점값이라 매출과 대 보지 않는다.
    for k_, v_ in KR_SEG.items():
        o_ = v_.get("ord") or {}
        if k_ in on_screen and o_.get("pts") and len(o_["pts"]) >= 2:
            ord_out[k_] = {"names": list(o_["names"]), "pts": [list(r_) for r_ in o_["pts"]][-SEG_KEEP - 4:], "ax": "수주"}
    pct_ = geo_pct_quarters(geo_out, on_screen)
    print(f"  지역 비중을 글로만 적는 회사 — 분기 매출 × 비중으로 그린 지역 그림(회원님 12/25): {len(pct_)}곳 {pct_}")
    by_m = Counter(k.split(":")[0] for k in geo_out)
    by_o = Counter(k.split(":")[0] for k in ord_out)
    print(f"  지역별 매출 {len(geo_out):,}종목 {dict(by_m)} · 수주 {len(ord_out):,}종목 {dict(by_o)}")
    # 실시간 서버가 실적 보도자료의 부문 표를 AI 로 읽은 것 — 10-Q 보다 며칠~몇 주 빠르다.
    # 회원님(10/30): "3분기 실적은 가져오는데 왜 3분기 브레이크다운은 못 가져오냐."
    # 서버가 사이트 표기 이름 그대로 받아 오고, 합이 그 분기 총매출과 맞을 때만 담겼다.
    # 이미 그 분기가 있으면(10-Q 가 들어오면) 손대지 않는다 — 공식 자료가 이긴다.
    # 받는 것도 빌드가 한다 — 3분 루프는 몇 시간짜리 실행이라 워크플로 단계를 고쳐도 다음 실행까지
    # 안 먹는다(10/30). 빌드는 바퀴마다 새 코드로 돈다. 못 받으면 저장소에 있던 것을 쓴다.
    if RT_URL:
        try:
            got = rtget.get_json(RT_URL.rstrip("/") + "/api/segs", timeout=15, have=HERE / "data" / "segments_ai.json")
            if isinstance(got, dict) and got:
                (HERE / "data" / "segments_ai.json").write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
        except Exception as e:                                    # noqa: BLE001
            print(f"  ! 실시간 서버 부문 받기 실패: {e}")
    try:
        AI = json.loads((HERE / "data" / "segments_ai.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        AI = {}
    ai_n = 0
    seg_now = {}                     # 사이트 막대와 기준이 달라 못 이은 것 — 상세창에 '이번 분기 사업부별' 표로
    for k, r in AI.items():
        if k not in on_screen or not r.get("label"):
            continue
        # 손값(seg_hand)이 같은 기준(같은 이름)으로 깔린 회사는 alt 여도 잇는다 — 애니컬러처럼 공식 부문이 없어
        # 설명자료의 매출 구분을 손으로 깐 회사(12/14). 이름이 둘 이상 맞아야 붙는다(아래 검사).
        if (r.get("alt") and k not in SEG_HAND_KEYS) or not seg.get(k):
            continue                 # 기준이 다르면 이어 붙이지 않는다 — 아래 '지금 기준 시계열'이 대신한다
        lab, vals = r["label"], dict(zip(r.get("names") or [], r.get("vals") or []))
        cur = seg.get(k)
        if cur:
            labs = [p[0] for p in cur["pts"]]
            if lab in labs or (labs and lab_key(lab) <= lab_key(labs[-1])):
                continue
            if sum(1 for n in cur["names"] if vals.get(n) is not None) < 2:
                continue
            cur["pts"].append([lab] + [int(vals[n]) if vals.get(n) else None for n in cur["names"]])
            cur["ai"] = lab
        else:
            seg[k] = {"names": list(vals), "pts": [[lab] + [int(v) if v else None for v in vals.values()]], "ai": lab}
        ai_n += 1
    # 지금 기준 시계열 — 보도자료(이번·전년 분기)와 설명자료의 분기 추이 표를 AI 로 읽어 모은 것.
    # 네 칸 이상이고 사이트 막대보다 새면(또는 막대가 없으면) 그 회사의 사업부별 막대를 이걸로 바꾼다.
    # 옛 기준과 섞지 않는다. 회원님(10/30): "시계열이 중요하다."
    ser_n = 0
    for k, r in (AI.get("_series") or {}).items():
        if k not in on_screen:
            continue
        labs = sorted(r.get("pts") or {}, key=lab_key)
        cur = seg.get(k)
        if (k in SEG_HAND_KEYS or "seg" in US_NOTE_AX.get(k, ())) and cur:
            # 손값 회사는 통째로 바꾸지 않고, 손값 뒤 새 분기만 같은 이름 칸에 잇는다(애니컬러 12/14).
            for l in labs:
                if lab_key(l) <= lab_key(cur["pts"][-1][0]):
                    continue
                v = r["pts"][l]
                if sum(1 for n in cur["names"] if v.get(n) is not None) < 2:
                    continue
                cur["pts"].append([l] + [int(v[n]) if v.get(n) is not None else None for n in cur["names"]])
            continue
        if len(labs) < 4:
            continue
        if cur and lab_key(cur["pts"][-1][0]) >= lab_key(labs[-1]) and len(cur["pts"]) >= len(labs):
            continue
        names = r["names"]
        pts = [[l] + [r["pts"][l].get(n) for n in names] for l in labs]
        keep = [i for i, n in enumerate(names) if sum(1 for p in pts if p[i + 1] is not None) >= 2]
        if len(keep) < 2:
            continue
        seg[k] = {"names": [names[i] for i in keep],
                  "pts": [[p[0]] + [int(p[i + 1]) if p[i + 1] is not None else None for i in keep] for p in pts],
                  "src": "ai"}
        ser_n += 1
    if AI:
        print(f"  사업부별 매출: 보도자료 AI 판독으로 이번 분기를 이은 종목 {ai_n:,} · 지금 기준 시계열로 바꾼 종목 {ser_n:,}")
    # 사업부 칸에 지역 숫자가 그대로 들어간 것(클라우드플레어 — 사업부 그림이 지역 그림과 똑같이 두 번, 회원님 12/10).
    # 지역 표에 같은 이름·같은 값(2% 안)으로 있는 사업부 칸은 뺀다. 남은 칸이 둘 미만이거나 남은 것도 다 지역 이름이면 사업부 그림을 통째로 뺀다.
    seg_geo_dup = [0, 0]
    SEG_AS_GEO = {}      # 지역 그림과 같아서 뺀 사업부 그림 — 빈칸 목록(seg_holes·audit_gaps)에선 '있음'으로 본다. 안 그러면 수집기·AI 가 그 회사를 매번 다시 두드린다.
    for k_, g_ in geo_out.items():
        sg_ = seg.get(k_)
        if not sg_ or k_ in SEG_HAND_KEYS or "seg" in US_NOTE_AX.get(k_, ()):
            continue
        # 이번에 새로 들어온 지역 그림(주석 자료·손값, 12/24)은 이름만 보고 사업부 줄을 떼지 않는다 — 멀쩡한 그림이 깨진다.
        if "geo" in US_NOTE_AX.get(k_, ()) or "geo" in SEG_HAND_AX.get(k_, ()):
            got_ = _split_region(sg_, g_, {p_[0]: p_[1] for p_ in (FIN_PK.get(k_) or {}).get("points") or [] if p_[1]})
            if got_ is None:
                SEG_AS_GEO[k_] = seg.pop(k_)
                seg_geo_dup[0] += 1
                continue
            if got_:
                seg_geo_dup[1] += 1
            if got_ is not False:
                continue
        gi_ = {n_: j_ for j_, n_ in enumerate(g_["names"])}
        gm_ = {r_[0]: r_ for r_ in g_["pts"]}
        drop_ = []
        for j_, n_ in enumerate(sg_["names"]):
            if n_ not in gi_:
                continue
            ok_ = bad_ = 0
            for r_ in sg_["pts"]:
                a_ = r_[j_ + 1]
                q_ = gm_.get(r_[0])
                b_ = q_[gi_[n_] + 1] if q_ else None
                if a_ is None or b_ is None:
                    continue
                if abs(a_ - b_) <= 0.02 * max(abs(a_), abs(b_), 1):
                    ok_ += 1
                else:
                    bad_ += 1
            if ok_ >= 1 and ok_ >= bad_ * 3:
                drop_.append(j_)
        if not drop_:
            continue
        left_ = [j_ for j_ in range(len(sg_["names"])) if j_ not in drop_]
        if len(left_) < 2 or all(GEO_WORD.search(sg_["names"][j_]) for j_ in left_):
            SEG_AS_GEO[k_] = seg.pop(k_)
            seg_geo_dup[0] += 1
            continue
        rows_ = [[r_[0]] + [r_[j_ + 1] for j_ in left_] for r_ in sg_["pts"]]
        sg_["names"] = [sg_["names"][j_] for j_ in left_]
        sg_["pts"] = [r_ for r_ in rows_ if any(x_ is not None for x_ in r_[1:])]
        seg_geo_dup[1] += 1
    geo_gone_ = 0
    # 손값 파일에 "seg_drop": true — 수집기가 지역을 사업부 칸에 넣은 회사(넥스테이지·팩트셋, 12/10). 사업부 그림을 뺀다.
    for p_ in (HERE / "data" / "seg_hand").glob("*.json"):
        try:
            r_ = json.loads(p_.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if r_.get("seg_drop") and not r_.get("seg") and r_.get("key") in seg:   # 손값에 사업부가 있으면 그게 이미 이긴다
            del seg[r_["key"]]
            seg_geo_dup[0] += 1
        # "geo_drop": [분기…] — 수집기가 지역 칸에 다른 표(유형자산·점포 수·부문 합계)를 넣은 분기(에이조·아오야마상사·브리지스톤, 12/24).
        # 분기를 적어 두는 것은 수집기를 고친 뒤 새 분기는 그대로 서게 하려는 것이다. 손값에 지역이 있으면 그게 이미 이긴다.
        if r_.get("geo_drop") and not r_.get("geo") and r_.get("key") in geo_out:
            g_ = geo_out[r_["key"]]
            g_["pts"] = [x_ for x_ in g_["pts"] if x_[0] not in r_["geo_drop"]]
            geo_gone_ += 1
            if not g_["pts"]:
                del geo_out[r_["key"]]
    for k_, g_ in geo_out.items():        # 지역 표의 '부문 간 내부매출' 줄은 지역이 아니다(무라타·닛토보, 12/24)
        in_ = [j_ for j_, n_ in enumerate(g_["names"]) if not re.search(r"내부 ?매출|부문 ?간", n_)]
        if len(in_) < len(g_["names"]) and len(in_) >= 2 and k_ not in SEG_HAND_AX:
            g_["names"] = [g_["names"][j_] for j_ in in_]
            g_["pts"] = [[r_[0]] + [r_[j_ + 1] for j_ in in_] for r_ in g_["pts"]]
    print(f"  지역 칸에 다른 표가 들어간 분기를 뺀 회사(geo_drop): {geo_gone_}곳")
    for k_, dr_ in FIN_DROP.items():   # fin_cells 의 drop 분기는 사업부·지역 그림에서도 뺀다(ATI '3Q28' 같은 가짜 분기)
        for G_ in (seg, geo_out):
            if G_.get(k_):
                G_[k_]["pts"] = [r_ for r_ in G_[k_]["pts"] if r_[0] not in dr_]
    # 지역 그림의 빈 칸을 공시 원문 숫자로(data/seg_hand_cells.json 의 "geo_cells" — 회원님 12/12 "빵꾸 있는지도 겸사겸사").
    # 사업부 "cells" 와 같은 꼴: {분기: {지역 이름: 원 단위}}. 없는 분기는 줄을 새로 넣는다.
    for k_, v_ in (_read_stocks("seg_hand_cells.json").get("stocks") or {}).items():
        g_ = geo_out.get(k_)
        if not g_ or not v_.get("geo_cells"):
            continue
        for lab_, cells_ in v_["geo_cells"].items():
            row_ = next((r_ for r_ in g_["pts"] if r_[0] == lab_), None)
            if row_ is None:
                row_ = [lab_] + [None] * len(g_["names"])
                g_["pts"].append(row_)
                g_["pts"].sort(key=lambda r_: _lab_key(r_[0]))
            for nm_, val_ in cells_.items():
                if nm_ in g_["names"]:
                    row_[g_["names"].index(nm_) + 1] = val_
    swp_ = [(k_, *x_) for ax_, G_ in (("seg", seg), ("geo", geo_out)) for k_, g_ in G_.items()
            if k_ not in SEG_HAND_AX and ax_ not in US_NOTE_AX.get(k_, ()) for x_ in _seg_unswap(g_)]
    print(f"  두 사업부 이름표가 통째로 맞바뀐 칸을 바로잡음: {len(swp_):,}칸" + (" — " + " · ".join(" ".join(x_) for x_ in swp_[:12]) if swp_ else ""))
    fixd_ = [0, 0]
    for G_ in (seg, geo_out):
        for k_, g_ in G_.items():
            rev_ = {p_[0]: p_[1] for p_ in ((FIN_PK.get(k_) or {}).get("points") or [])}
            if _seg_fix_dup_rows(g_, rev_):
                fixd_[0] += 1
            if k_.startswith("jp:") and _seg_merge_split_cols(g_):
                fixd_[1] += 1
            # 모든 분기가 빈 줄은 범례에서 뺀다(워터스 '유럽연합' — 손값으로 비운 줄이 이름만 남았다)
            live_ = [j_ for j_ in range(len(g_["names"])) if any(r_[j_ + 1] is not None for r_ in g_["pts"])]
            if g_["pts"] and len(live_) < len(g_["names"]):
                g_["names"] = [g_["names"][j_] for j_ in live_]
                g_["pts"] = [[r_[0]] + [r_[j_ + 1] for j_ in live_] for r_ in g_["pts"]]
    print(f"  복사된 분기 비움 {fixd_[0]:,}곳 · 일본 쪼개진 이름 이음 {fixd_[1]:,}곳")
    # 멈춘 그림은 뺀다(회원님 12/12 "옛 브렉다운은 거추장스럽다"). 회사 최신 분기보다 **두 해(8분기) 넘게** 앞에서 끝난
    # 사업부·지역 그림은 옛 수집 찌꺼기다 — 필립모리스 지역 1Q21·도쿄일렉트론 사업부 4Q22 가 손값(2026 까지)과 나란히 떠 있었다.
    stale_ = [0, 0]
    for i_, G_ in enumerate((seg, geo_out)):
        for k_ in list(G_):
            f_ = FIN_PK.get(k_) or {}
            fp_ = f_.get("points") or []
            gp_ = [r_ for r_ in (G_[k_].get("pts") or []) if any(x_ is not None for x_ in r_[1:])]
            if not fp_ or not gp_:
                continue
            a_, b_ = _lab_key(gp_[-1][0]), _lab_key(fp_[-1][0])
            if (b_[0] - a_[0]) * 4 + (b_[1] - a_[1]) > 8:      # _lab_key 는 반기도 분기 단위(1H=2·2H=4)
                del G_[k_]
                stale_[i_] += 1
            # 최근 네 분기가 모두 **줄 하나**뿐인 그림 — 쪼갠 게 아니다(퀀타 서비스: 매출의 18% 짜리 줄 하나, GSK 29%). 회원님 12/12 "수상한 회사들".
            elif all(sum(x_ is not None for x_ in r_[1:]) <= 1 for r_ in gp_[-4:]):
                del G_[k_]
                stale_[i_] += 1
    print(f"  두 해 넘게 멈춘 그림·줄 하나뿐인 그림 뺌: 사업부 {stale_[0]:,} · 지역 {stale_[1]:,}")
    # **같은 그림 두 벌**(회원님 12/15 에어비앤비: 지역별 매출이 사업부 칸과 지역 칸에 똑같이 두 번 — "말하지 않아도 알아서").
    # 위의 검사는 이름이 같아야만 잡는다 — 'EMEA(유럽·중동·아프리카)' 와 '유럽·중동·아프리카'처럼 번역만 다르면 놓쳤다.
    # 여기는 **값**으로 본다: 최근 8분기에서 사업부 줄마다 값이 2% 안으로 같은 지역 줄을 찾고, 짝지은 줄이 둘 이상이며
    # 짝지은 줄이 양쪽 그림 모두 최근 4분기 매출의 95% 이상이면 같은 그림이다. 하나만 남긴다 —
    # 사업부 그림이 사실 지역이면(축이 '지역'이거나 줄 이름이 전부 지역) 사업부 쪽을, 아니면(허쉬·킴벌리클라크처럼
    # 사업부 이름이 지역 칸에 들어간 것) 지역 쪽을 뺀다. 손값 사업부(SEG_HAND_KEYS)는 늘 남긴다.
    def _dup_cols(r_, labs_):
        return {n_: {p_[0]: p_[j_ + 1] for p_ in r_["pts"] if p_[0] in labs_ and p_[j_ + 1] is not None}
                for j_, n_ in enumerate(r_["names"])}

    def _recent_share(r_, names_):
        rows_ = [p_ for p_ in r_["pts"] if any(x_ is not None for x_ in p_[1:])][-4:]
        tot_ = sum(abs(x_) for p_ in rows_ for x_ in p_[1:] if x_ is not None)
        got_ = sum(abs(p_[j_ + 1]) for p_ in rows_ for j_, n_ in enumerate(r_["names"]) if n_ in names_ and p_[j_ + 1] is not None)
        return got_ / tot_ if tot_ else 0.0

    same_, kept_two_ = {"seg": [], "geo": []}, []
    geo_same_ = same_["geo"]                    # 아래에서 same_ 을 다른 뜻으로 다시 쓴다
    for k_ in list(seg):
        g_ = geo_out.get(k_)
        if not g_ or not g_.get("pts") or not seg[k_].get("pts"):
            continue
        sg_ = seg[k_]
        labs_ = {p_[0] for p_ in [p_ for p_ in sg_["pts"] if any(x_ is not None for x_ in p_[1:])][-8:]}
        ca_, cb_ = _dup_cols(sg_, labs_), _dup_cols(g_, labs_)
        pairs_, used_ = [], set()
        for n_, a_ in ca_.items():
            for m_, b_ in cb_.items():
                if m_ in used_:
                    continue
                ok_ = sum(1 for l_, x_ in a_.items() if b_.get(l_) is not None and abs(x_ - b_[l_]) <= 0.02 * max(abs(x_), abs(b_[l_]), 1))
                bad_ = sum(1 for l_, x_ in a_.items() if b_.get(l_) is not None) - ok_
                if ok_ >= 2 and ok_ >= bad_ * 3:
                    pairs_.append((n_, m_))
                    used_.add(m_)
                    break
        if len(pairs_) < 2:
            continue
        if min(_recent_share(sg_, {a_ for a_, _ in pairs_}), _recent_share(g_, {b_ for _, b_ in pairs_})) < 0.95:
            continue
        live_ = [n_ for n_ in sg_["names"] if ca_.get(n_)]
        hand_ = SEG_HAND_AX.get(k_, set())
        if hand_ == {"geo"}:                 # 지역만 손으로 옮겼다(에어비앤비) — 손값 지역 그림을 남긴다
            seg_is_geo_ = True
        elif hand_ == {"seg"} or US_NOTE_AX.get(k_) == {"seg"}:
            seg_is_geo_ = False
        else:
            seg_is_geo_ = sg_.get("ax") == "지역" or bool(live_ and all(GEO_WORD.search(n_) for n_ in live_))
        if seg_is_geo_:
            GEO_MOVED[0] += _rows_to_geo(sg_, g_)
            if ("geo" in US_NOTE_AX.get(k_, ()) or "geo" in hand_) and _left_behind(sg_, g_) >= 8:
                kept_two_.append(k_)         # 요즘 분기만 같고 옛 분기는 다른 나눔이다(게르다우 — 특수강 사업부) — 둘 다 둔다
                continue
            SEG_AS_GEO[k_] = seg.pop(k_)
            same_["seg"].append(k_)
        else:
            if "geo" in US_NOTE_AX.get(k_, ()) or "geo" in hand_:       # 새로 채운 지역 그림에만 있던 분기는 사업부 그림에 옮겨 두고 뺀다
                GEO_MOVED[0] += _rows_to_geo(g_, sg_)
            del geo_out[k_]
            same_["geo"].append(k_)
    print(f"  사업부·지역 그림이 값까지 똑같아 하나 뺌: 사업부 쪽 {len(same_['seg'])}곳 {same_['seg'][:12]} · "
          f"지역 쪽 {len(same_['geo'])}곳 {same_['geo'][:12]} · 지역 그림으로 옮긴 분기 {GEO_MOVED[0]}"
          + (f" · 옛 분기가 달라 둘 다 둠 {kept_two_[:12]}" if kept_two_ else ""))
    # 한 그림 안에서 **두 줄이 값까지 똑같은 것**도 같은 줄 두 번이다(엔씨노 '구독'·'라이선스 & 서비스' — 이름만 바꾼 것,
    # 보잉 수주 '수주잔고(RPO)'·'수주잔고'). 같이 있는 분기가 셋 이상이고 모두 0.5% 안이면 한 줄로 합친다 —
    # 최근 분기까지 이어진 이름을 남기고, 빈 분기는 다른 줄 값으로 메운다.
    twin_ = []
    for G_ in (seg, geo_out, ord_out):
        for k_, g_ in G_.items():
            while True:
                nm_ = g_["names"]
                cs_ = [{r_[0]: r_[j_ + 1] for r_ in g_["pts"] if r_[j_ + 1] is not None} for j_ in range(len(nm_))]
                hit_ = None
                for i_ in range(len(nm_)):
                    for j_ in range(i_ + 1, len(nm_)):
                        sh_ = [l_ for l_ in cs_[i_] if l_ in cs_[j_]]
                        if len(sh_) >= 3 and all(abs(cs_[i_][l_] - cs_[j_][l_]) <= 0.005 * max(abs(cs_[i_][l_]), 1) for l_ in sh_):
                            hit_ = (i_, j_)
                            break
                    if hit_:
                        break
                if not hit_:
                    break
                i_, j_ = hit_
                last_ = lambda c_: max((_lab_key(l_) for l_ in c_), default=(0, 0))
                keep_, drop_ = (j_, i_) if last_(cs_[j_]) > last_(cs_[i_]) else (i_, j_)
                for r_ in g_["pts"]:
                    if r_[keep_ + 1] is None:
                        r_[keep_ + 1] = r_[drop_ + 1]
                g_["names"] = [n_ for t_, n_ in enumerate(nm_) if t_ != drop_]
                g_["pts"] = [[r_[0]] + [x_ for t_, x_ in enumerate(r_[1:]) if t_ != drop_] for r_ in g_["pts"]]
                twin_.append(f"{k_} {nm_[drop_]}→{nm_[keep_]}")
    print(f"  한 그림 안에 값이 똑같은 두 줄 합침 {len(twin_)}곳 {twin_[:10]}")
    print(f"  사업부 칸이 지역 숫자와 똑같아 뺌: 사업부 그림 통째로 {seg_geo_dup[0]:,}곳 · 지역 칸만 {seg_geo_dup[1]:,}곳")
    if SEG:
        note = f"  사업부별 매출 {len(seg):,}종목"
        if tossed:
            note += (f" · 같은 표가 두 벌이라 뺀 종목 {len(tossed)}"
                     f" ({', '.join(sorted(tossed)[:6])})")
        print(note)

    # **부문 구멍은 스스로 드러나야 한다.** 회원님이 종목 하나를 짚어 물어봐야
    # 알게 되면 그건 우리가 못 본 것이다("꼭 이렇게 내가 말하지 않아도 전종목 다
    # 해줘 시총 1조 이상"). 큰 종목의 커버리지를 빌드 때마다 적고, 시장별로 제일
    # 큰 미커버 종목을 이름으로 부른다 — 원인을 짚는 실마리가 된다.
    jo = 1e12 / USD_KRW / 1e9              # 1조원을 십억 달러로
    big = {}
    for p in packed:
        if p[11] and p[11] >= jo:
            k = p[9] + ":" + p[1]
            big[k] = max(big.get(k, 0), p[11])
    if big:
        gap = sorted(((v, k) for k, v in big.items() if k not in seg), reverse=True)
        print(f"  시총 1조원 이상 {len(big):,}종목 중 부문 차트 "
              f"{len(big) - len(gap):,} ({(len(big) - len(gap)) / len(big) * 100:.0f}%)"
              + (f" · 없음 {len(gap):,}" if gap else ""))
        for m in MARKET_ORDER:
            mine = [(v, k) for v, k in gap if k.startswith(m + ":")]
            tot = sum(1 for k in big if k.startswith(m + ":"))
            if mine and tot:
                names = ", ".join(k.split(":")[1] for _v, k in mine[:5])
                print(f"    {MARKETS[m]['ko']} {len(mine):,}/{tot:,} 없음 — 큰 것부터: {names}")

    # **'발표는 났는데 그 분기가 없는' 것도 같이 드러낸다.** 부문 커버리지만
    # 재던 시절에 아메르스포츠를 놓쳤다 — 부문이 아니라 **수치**가 3월 분기에
    # 멈춰 있었고, 회원님이 짚어 물어보시고서야 알았다("얌마 아머스포츠 실적
    # 나왔는데 왜 업뎃 안해?"). 발표일이 이미 지났는데(어제까지) 그 분기가 우리
    # 기록에 없으면 그건 발표가 없는 게 아니라 **우리가 못 받은 것**이다.
    # 잣대는 수집기들과 한 벌이다 — 발표일 백 일 앞에서 끝난 분기가 없으면 빈 것.
    if big:
        y = (date.today() - timedelta(days=1)).isoformat()
        lo = (date.today() - timedelta(days=30)).isoformat()
        late = []
        for p_ in packed:
            k = p_[9] + ":" + p_[1]
            if k not in big or not (lo <= p_[0] <= y):
                continue
            pts = (FIN.get(k) or {}).get("points") or []
            last = pts[-1].get("end", "") if pts else ""
            want = (date.fromisoformat(p_[0]) - timedelta(days=100)).isoformat()
            if last < want:
                late.append((big[k], k, p_[0], last or "없음"))
        late = sorted({(c, k, d, l) for c, k, d, l in late}, reverse=True)
        seen_k, uniq = set(), []
        for c, k, d, l in late:
            if k not in seen_k:
                seen_k.add(k)
                uniq.append((c, k, d, l))
        if uniq:
            print(f"  발표는 났는데 그 분기가 없는 종목 {len(uniq):,}"
                  f" (시총 1조원 이상 · 최근 30일)")
            for c, k, d, l in uniq[:6]:
                print(f"    {k} 발표 {d} · 우리 최신 {l}")

    # 실적 브리핑 재료 둘. 회사가 공시한 통기 예상(일본 결산단신의 예상란)과
    # 공시 원문에서 옮긴 한국어 코멘트(briefs.py). 코멘트는 (종목, 분기) 열쇠라
    # 다음 분기가 오면 자동으로 내려간다 — 낡은 말이 새 분기에 붙는 것을 막는다.
    try:
        dual_fill(seg, geo_out, seg_now, ord_out)
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 홍콩·미국 동시 상장 메우기 실패: {e!r}")
    _gp_late()   # 동시 상장 짝에서 옮겨 온 분기(트립닷컴 2020·미니소 2021)에도 붙인다 — 빈칸에만 넣으니 두 번 불러도 같다(12/24)
    _gp_cells()  # 이미 있던 틀린 GPM(엑셀에너지·메르카도리브레·ITW …)을 공시 값으로
    try:                                          # 사업부·지역·수주 그림의 틀린 칸 — 사업부별 이익(segop_out)이 고친 매출을 보게 그 앞에서
        n1, n2 = fixcells.late(fixcells.load(), FIN_PK, seg, geo_out, ord_out)
        print(f"  틀린 그림을 공시 값으로: {n2:,}그림 · 화면 실적에서 다시 바로잡은 칸 {n1:,}")
        dup_, same_ = [], []                      # 같은 부문이 두 이름으로 나란히 실려 막대가 두 배가 된 것(다이이치건설공업 「건설」·「건설 사업」)
        for g_ in (seg, geo_out):
            for k_ in list(g_):
                got_ = fixcells.dup_cols(g_[k_], {q_[0]: q_[1] for q_ in (FIN_PK.get(k_) or {}).get("points") or []})
                if got_:
                    g_[k_] = got_[0]
                    dup_.append(f"{k_} {got_[1][0]}")
                got_ = fixcells.same_names(g_[k_])
                if got_:
                    g_[k_] = got_[0]
                    same_.append(f"{k_} {got_[1][0]}")
        print(f"  같은 값이 두 이름으로 나란히 실린 그림을 고침: {len(dup_):,}곳 {' · '.join(dup_[:12])}")
        print(f"  이름이 띄어쓰기만 다른 같은 줄을 하나로: {len(same_):,}곳 {' · '.join(same_[:12])}")
    except Exception as e:                        # noqa: BLE001
        print(f"  !!!!! 틀린 그림 고치기 실패: {e!r} !!!!!")
    try:
        sop_out = segop_out(seg, geo_out, on_screen)
        geoy_out = geo_year_out(seg, geo_out, on_screen, set(geo_same_))
    except Exception as e:                        # noqa: BLE001
        sop_out = {}
        print(f"  !!!!! 사업부별 이익 만들기 실패: {e!r} !!!!!")
    kpi_out = ord_kpi_tidy(ord_out, load_kpi(on_screen))
    told = {}
    for r in packed:
        if (r[14:] or [0])[0] == 1:
            told[f"{r[9]}:{r[1]}"] = max(told.get(f"{r[9]}:{r[1]}", ""), r[0])
    fcst = {k: v for k, v in load_fcst(told).items() if k in on_screen}
    briefs = {k: v for k, v in BRIEFS.items() if k in on_screen}
    if fcst:
        print(f"  회사 통기 예상(가이던스) {len(fcst):,}종목")
    if briefs:
        print(f"  실적 코멘트(한국어) {len(briefs):,}종목")

    _moved = tag_old_names(packed) | tag_old_names(nodate)
    if NAME_MOVES:
        print(f"  이름 바뀐 회사: 장부 {len(NAME_MOVES)}곳 · 화면에 (구 옛 이름) {len(_moved)}곳"
              + (" — " + " ".join(sorted(_moved)[:12]) if _moved else ""))
    tail_next(seg, "seg")
    tail_next(geo_out, "geo")
    payload = {
        "rows": packed,
        "nodate": nodate,
        # 빌드가 뺀 종목(은행·리츠·부동산·ETF…). 실시간 이벤트가 새 줄로 되살리지 못하게 화면이 본다(12/1 — 부동산 146A·3261·3475 가 실시간 줄로 떴다).
        "out": sorted(OUT_KEYS | blocked_set()),          # BLOCKED = 회원님 영구 제외 — 캘린더에 없어도(DSC) 실시간 줄로 못 되살게
        "notable": notable,
        "groupOrder": {m: DICTS[m].GROUP_ORDER for m in MARKET_ORDER},
        "holidays": {m: {d: holiday_ko(n) for d, n in HOLIDAYS[m].items()}
                     for m in MARKET_ORDER},
        "okDays": ok_days,
        # 홍콩은 '이미 나온 공시'만 모은다. 그래서 내일 칸이 비어 있는 것은
        # 못 받아서가 아니라 아직 공시가 없어서다. 둘을 같은 말로 적으면
        # "홍콩은 왜 내일부터 수집을 안 하나"로 읽힌다(실제로 그렇게 읽혔다).
        "pastOnly": [m for m in MARKET_ORDER if MARKETS[m].get("past_only")],
        # 칩 숫자 = 기업 수(회원님 12/12 — 발표 건수는 알 필요 없다)
        "markets": [dict(mm, count=len({r[1] for r in packed if r[9] == mm["id"]})) for mm in mkt_meta],
        "nCos": len({(r[9], r[1]) for r in packed}),
        "weeks": weeks,
        "defaultWeek": default_week,
        "today": today,
        "sources": sources,
        # 규모 필터 눈금. 원 단위로 매기되 실제 비교는 달러(십억)로 한다.
        "capSteps": [{"jo": j, "usdB": round(j * 1e12 / USD_KRW / 1e9, 2)}
                     for j in CAP_STEPS],
        "usdKrw": KRW_NOW,
        "rates": RATES_NOW,
        # 시총 데이터가 있는 시장. 없는 시장에는 규모 필터를 적용할 수 없다.
        "capMarkets": sorted({p[9] for p in packed if p[11]}),
        "capCover": cap_cover,
        "fcst": fcst,
        "briefs": briefs,
        # **시총이 캘린더 원본에 같이 오는 시장.** 규모 필터에서 '시총을 모르는
        # 종목'을 감춰도 되는지는 수집률이 아니라 이걸로 갈라야 한다.
        # 미국은 나스닥이 시총을 같이 주므로 비어 있으면 정말 값이 없는 종목이다.
        # 일본·홍콩은 따로 받아 붙이는 거라 비어 있으면 '아직 못 받았다'는 뜻이고,
        # 거기엔 히로세전기(8,828억엔) 같은 회사가 섞여 있다 — 지우면 안 된다.
        # (수집률로 갈랐다면 일본 97.6%·홍콩 99.2%라 오히려 그쪽이 지워졌을 것이다.)
        "capInline": [m for m in MARKET_ORDER if MARKETS[m].get("cap")],
        # 시총을 못 받은 일본 회사 가운데 규모 필터를 그대로 통과시킬 회사(큰 회사) — nocap_keep_jp.
        "capKeep": nocap_keep_jp(packed),
        # 실적 수치. 캘린더에 실린 종목 것만, 그중에서도 알맹이가 있는 것만
        # 싣는다. 수집 쪽에는 '두드려 봤지만 자료가 없더라'는 표시만 남은 기록도
        # 있는데(v/ts/none), 그건 다음에 또 두드릴지 정하는 데만 쓰고 화면에는
        # 필요 없다. 그대로 실으면 index.html 만 몇 배로 부푼다.
        # 연간 수치는 **점을 싣지 않는다.** 화면에 그리지 않기로 했으므로 실어봐야
        # 파일만 무거워진다. 다만 'freq' 는 남겨서 "분기를 못 구했다"와
        # "아직 안 받았다"를 화면에서 가려 말할 수 있게 한다.
        #
        # 점은 [라벨, 매출, 영업이익] 배열로 눕힌다. 이름표를 종목마다 스무 번씩
        # 되풀이하면 그것만으로 파일이 반 메가 늘어난다. 종료일과 순이익은
        # 화면에서 안 쓰므로 빼고, 자료 파일에는 그대로 남겨 둔다.
        # 상세창 연간 표. 위의 "fcst"(회사 통기 예상)와 이름이 겹쳐 그걸 덮어쓰고
        # 있었다 — 따로 "ann" 으로 싣는다.
        "ann": ann_siblings(ann_kr(ann_yahoo(ann_fallback(pack_fcst(packed + nodate), packed + nodate, fcst), packed + nodate), packed + nodate), packed + nodate),
        # 실적 8-K 가 잡힌 미국 종목 — 나스닥 EPS 를 기다리지 않고 ✓ 를 단다.
        "live": {s: [v["date"], v.get("url", "")] for s, v in LIVE.items() if v.get("acc")},
        # 실시간 서버(Railway) 주소 — realtime/URL. 있으면 화면이 거기서 새 실적을 직접 받는다.
        "rt": RT_URL,
        "fin": FIN_PK,
        "acq": load_acq(FIN_PK),
        # 무엇을 파는 회사인가. 한국어는 사람이 쓴 것(descriptions.py), 원문은
        # 받아온 것(desc.json). 화면에 실린 종목 것만 싣는다.
        "descKo": {k: drop_name_lead(v, names_of.get(k, ())) for k, v in dict(_desc_ai(), **DESC_KO).items() if k in on_screen},   # 사람이 쓴 것(DESC_KO)이 AI 번역을 이긴다
        "sur": load_surprise(on_screen),
        "holders": load_holders(on_screen),
        "px": load_px(on_screen),
        "qa": load_qa(on_screen),
        "conf": load_conf(on_screen),
        "board": load_board(packed),
        "desc": {k: v["t"] for k, v in DESC.items()
                 if v.get("t") and k in on_screen and k not in DESC_KO},
        # 사업부별 매출. "매출이 늘었다"보다 "어디서 늘었다"가 중요할 때가 있다.
        # 지금은 미국 종목만 — 일본·홍콩은 소스에 부문 페이지가 없다.
        # 합이 총매출과 안 맞는 종목은 여기서 걸러진다(seg_fit).
        "seg": seg,
        # 사업부별 이익(누적 막대)·이익률(꺾은선) — {names, pts, m, b, ci, marks}. 재료·검산은 segop.py(회원님 12/24)
        "sop": sop_out,
        "segNow": seg_now,
        "segNone": seg_none(on_screen, seg),
        # 지역별 매출 · 수주(수주고·수주잔고·RPO) — 사업부 그림과 같은 꼴로 그린다(회원님 11/02).
        "geo": geo_out,
        # 분기에 지역을 안 내는 회사의 **연간** 지역 매출(회원님 12/25) — {names, pts: [["FY25", …]], fy: 결산월, cur, marks}. 여기만 연간 막대를 그린다.
        "geoy": geoy_out,
        # 분기 평균 환율(1 USD = x 통화, 열쇠 "YYYY-MM" 분기 끝 달) — 「실적 비교」가 mil USD 로 통일할 때만 쓴다(scrape_fx.py)
        "fx": load_fx(FIN_PK),
        # 한국 GP(gp_q.json 과 같은 꼴) — 비교 탭 GPM. 화면이 gp_q.json 을 받을 때 합친다.
        "gpKr": gp_kr(on_screen),
        # 자동 수집이 없는 시장(한국) — 푸터가 '회사가 발표하면 그날 채워진다'고 말하지 않게
        "noAuto": [m for m in MARKET_ORDER if MARKETS[m].get("auto") is False],
        "euSa": {c: v["sa"] for c, v in companies_eu.COMPANIES.items()},
        # 회사 IR 이 따로 낸 자세한 지역(휴젤 톡신·필러 — 공시 지역은 국내·국외뿐, 회원님 12/23) — 지역별 그림 밑에 하나 더 그린다
        "geo2": {k: v["geo2"] for k, v in KR_SEG.items() if k in on_screen and v.get("geo2")},
        "ord": ord_out,
        # 운영 지표(매장 수·회원 수 등) — 회사 공시에서 손으로 옮긴 것(data/kpi_hand.json · 회원님 12/15 핏이지). 매출이 아니라 따로 그린다.
        "kpi": kpi_out,
        # 일본 월매출(月次). [날짜, 시각, 코드, 한글명, 원문명, 대상월, 달정확도,
        #                  제목, 첨부, 시총, 업종] — 여기는 '무엇을 언제 냈나'고
        # 숫자는 monthlyNum 에 따로 있다(못 읽은 종목은 거기 없다).
        "monthly": monthly_names(monthly, packed),       # 원장에서 뒤늦게 붙는 줄까지 다 붙은 다음에
        "monthlyNum": monthly_nums,
        "monNone": mon_none(monthly_nums),
        "monSect": load_monthly_sector(monthly_nums),
        "monthlyOv": load_monthly_ov({r[2] for r in monthly}),
    }

    try:                                          # 수집기들이 '이미 채운 분기'를 다시 안 보게 — 회사별 빈 분기 종료일(11/05)
        write_seg_holes({**SEG_AS_GEO, **payload["seg"]}, payload.get("sop"))
    except Exception as e:                        # noqa: BLE001
        print(f"  ! 빈 분기 목록 실패: {e!r}")
    try:
        # 한국은 수집기가 없다(kr_pack.py 로 손으로 묶는다) — 빈칸 목록에 올리면 다른 시장 수집기가 kr: 열쇠를 두드린다
        audit_gaps([p for p in packed if p[9] not in ("kr", "eu")], {k: v for k, v in payload["fin"].items() if not k.startswith(("kr:", "eu:"))}, {**SEG_AS_GEO, **payload["seg"]})
    except Exception as e:                        # noqa: BLE001 — 점검이 실패해도 페이지는 만든다
        print(f"  ! 빈칸 점검 실패: {e!r}")

    # **러너는 UTC 로 돈다.** 예전에는 datetime.now() 에 "KST" 만 붙였는데,
    # 그러면 화면에 늘 아홉 시간 뒤처진 시각이 뜬다 — 오후 5시에 봤는데
    # "갱신 07:49 KST" 라고 적혀 있으니 하루 종일 안 돌아간 것처럼 보인다.
    now_utc = datetime.now(timezone.utc)
    stamp = (now_utc + timedelta(hours=9)).strftime("%Y-%m-%d %H:%M KST")
    build_ver = now_utc.strftime("%Y%m%d%H%M%S")
    # 시장별 숫자도 화면에 실린 발표 수(packed)로 — 예전엔 제외 규칙 전 원자료 수라 합계와 안 맞았다(회원님 12/12)
    n_mkt = Counter(r[9] for r in packed)
    parts = " · ".join(f'{flag_html(m)} {MARKETS[m]["ko"]} <b>{n_mkt.get(m, 0):,}</b>'
                       for m in have)
    head = (f'{parts} · 합계 <b>{len(packed):,}건</b> · '
            f'수집 <b>{all_ok[0]} ~ {all_ok[-1]}</b> · 갱신 {stamp}'
            if all_ok else f'{parts} · 갱신 {stamp}')

    # 기계 변환은 일본에만 해당한다. 미국·홍콩은 영문 원문을 그대로 쓴다.
    jp_lvl = Counter(p[8] for p in packed if p[9] == "jp")
    jp_total = sum(jp_lvl.values())
    tl_note = (f'일본 회사명 {jp_total:,}건 중 <b>{jp_lvl[2] + jp_lvl[1]:,}건</b>은 사전 표기, '
               f'<b>{jp_lvl[0]:,}건</b>은 기계 변환입니다. '
               f'미국·홍콩은 원본이 영문이라 사전에 있으면 한글명, 없으면 영문명을 그대로 씁니다.'
               if jp_total else
               '미국·홍콩은 원본이 영문이라 사전에 있으면 한글명, 없으면 영문명을 그대로 씁니다.')

    # 시장 색은 markets.py 한 군데서만 정한다. CSS 변수로 흘려보낸다.
    mkt_css = "\n".join(
        f'.m-{m} {{ --mk:{MARKETS[m]["accent"]}; }}' for m in MARKET_ORDER)

    # k(천) 단위 금지 검사(회원님 12/17 트위스트 바이오) — 화면 코드에 천 단위 눈금이나 'k USD' 가 다시 들어오면 빌드를 멈춘다.
    # 단위는 화면(JS)이 고르므로 눈금 표(SCALES·STEP_SM)에서 1e3 을 막으면 어떤 회사·어떤 앞날의 자료도 k 로 안 나온다.
    _kbad = re.findall(r"\[1e3,\s*'[kK]'\]|\bk (?:USD|HKD|JPY|EUR|GBP|CAD|AUD|CHF|CNY|TWD|SGD)\b", TEMPLATE)
    if _kbad:
        raise SystemExit(f"build.py: k(천) 단위가 화면 코드에 있다 — mil 아래 눈금은 쓰지 않는다: {_kbad[:5]}")

    html = TEMPLATE.replace("__ICON__", logo_href()) \
                   .replace("__FLAGCSS__", flag_css()) \
                   .replace("__HEAD__", head) \
                   .replace("__TLNOTE__", tl_note) \
                   .replace("__MKTCSS__", mkt_css) \
                   .replace("__MOTION__", (HERE / "motion.js").read_text(encoding="utf-8")) \
                   .replace("__BUILDVER__", build_ver)
    # 가벼운 판(12/24, lite_page.py) — 회사별 자료는 data/co/ 조각으로. 되돌려 견줘서 다르면 예전처럼 통짜로 싣는다.
    full = split_payload(payload)
    lite, shards = lite_page.split(full) if lite_page.ON else (full, None)
    if not lite_page.ON:
        pass
    elif lite_page.check(full, lite, shards):
        print(f"  회사별 자료 조각 {lite_page.write(HERE, shards)}/{len(shards)}개 새로 씀")
    else:
        print("  ! 가벼운 판이 원본과 달라 통짜로 싣는다 — lite_page.py 를 볼 것")
        lite = full
    html = html.replace("__DATA__", lite_page.dumps(lite))
    write_guide_site()
    OUT.write_text(html, encoding="utf-8")
    VERSION.write_text(build_ver + "\n", encoding="utf-8")
    kb = OUT.stat().st_size / 1024
    print(f"{OUT}  ({kb:,.0f} KB)")
    for m in MARKET_ORDER:
        n = len(data[m]["rows"]) if data[m] else 0
        days = len(ok_days[m])
        state = f"{n:>6,}건 / {days:>3}일" if data[m] else "     미수집 — " + MARKETS[m]["scraper"]
        print(f"  {MARKETS[m]['flag']} {MARKETS[m]['ko']:<3} {state}")
    if monthly:
        mcodes = {m[2] for m in monthly}
        mper = {m[5] for m in monthly}
        nm = sum(len(v["m"]) for v in monthly_nums.values())
        nrev = sum(1 for v in monthly_nums.values() for r in v["m"] if r[1] is not None)
        print(f"  🇯🇵 월매출 {len(monthly):,}건 / {len(mcodes):,}개사 / "
              f"{len(mper)}개월치")
        print(f"     수치 {len(monthly_nums):,}개사 / {nm:,}개월 "
              f"(금액 {nrev:,} · 나머지는 전년비만)")
    print(f"  합계 {len(packed):,}건 / 주목 {notable_hits:,}건 / {len(weeks)}주")
    if per_day:
        busiest = max(per_day.items(), key=lambda kv: kv[1])
        print(f"  최다 {busiest[0]} {busiest[1]:,}건")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<!-- **폰에서도 PC 화면 그대로 그린다.** width=device-width 로 두면 폰 폭(390px 쯤)이
     그대로 CSS 폭이 되어 @media 가 걸리고, 캘린더가 한 줄짜리로 쌓인다. 한 주를
     나란히 놓고 보는 것이 이 화면의 전부인데 세로로 쌓이면 그게 없어진다.
     폭을 1440 으로 못박으면 브라우저가 페이지 전체를 줄여 그리므로 데스크톱과
     같은 다섯 칸이 나오고, 손가락으로 확대해서 본다.
     폰 폭에 맞추는 버튼은 두지 않는다 — 누르면 되돌아오지 못했다(11/19). -->
<meta name="viewport" id="vp" content="width=1440">
<script>
/* 「폰 화면에 맞추기」 버튼은 걷어냈다(11/19 회원님: "눌렀더니 PC 화면으로 복구가 안 돼").
   예전에 눌러 둔 기기에 남은 선택을 지워 PC 화면으로 되돌린다. */
try { localStorage.removeItem('esFit'); } catch (e) {}
/* 새로고침하면 처음 상태로(회원님 12/22: "계속 새로고침 해도 전에 봤던 게 남아있더라"). 비교하던 회사·기간·로그·달러·누적 막대를
   브라우저에 남기지 않고, 예전에 남긴 것(localStorage)도 지운다. 단 새 빌드를 받으려고 **페이지가 스스로** 다시 열 때는 보던 것이
   사라지면 안 되므로 esStash 가 sessionStorage 에 잠깐 맡기고, 다음 화면이 한 번 꺼내 쓰고 지운다. */
const ES_KEEP = (() => {
  let k = null;
  try {
    ['es.cmp.v1', 'es.cmp.v2', 'es.pxlog', 'es.finrg', 'es.finusd', 'es.segstk'].forEach(x => localStorage.removeItem(x));
    k = JSON.parse(sessionStorage.getItem('esKeep') || 'null');
    sessionStorage.removeItem('esKeep');
    const nav = performance.getEntriesByType('navigation')[0];
    if (nav && nav.type === 'reload') k = null;              // 사람이 누른 새로고침 — 맡긴 것이 있어도 버린다
  } catch (e) {}
  return k || {};
})();
function esStash() {
  try { sessionStorage.setItem('esKeep', JSON.stringify(typeof esState === 'function' ? esState() : ES_KEEP)); } catch (e) {}
}
</script>
<!-- GitHub Pages는 같은 URL에 새 파일을 덮어쓴다. 캐시가 남으면 지난주 일정을
     이번주로 착각하게 되므로 매번 새로 받도록 강제한다. -->
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<script>
/* GitHub Pages/CDN 이 예전 index.html 을 잡고 있어도, 한 번 최신판을 받은 뒤부터는
   version.txt 를 no-store 로 확인해 새 빌드가 있으면 query string 을 바꿔 강제 갱신한다.
   **본문을 받기 전에 먼저 묻는다** — 다 받은 뒤에 물으면 옛 판을 그리고 나서 처음부터 또 받는다(12/24). */
const ES_BUILD = "__BUILDVER__";
(() => {
  fetch('./version.txt?t=' + Date.now(), {cache:'no-store'})
    .then(r => r.ok ? r.text() : '')
    .then(v => {
      v = (v || '').trim();
      if (!v || v === ES_BUILD) return;
      const u = new URL(location.href);
      if (u.searchParams.get('_v') === v) return;       // 이미 그 판을 달라고 했는데 아직 안 왔다 — 되풀이하지 않는다
      u.searchParams.set('_v', v);
      u.hash = '';                         // 「#mnMeta」 꼬리를 들고 다시 열면 월매출로 내려간다(11/19)
      esStash();
      location.replace(u.toString());
    }).catch(() => {});
})();
</script>
<title>Earning Samurai</title>
<!-- 대표 아이콘. 그림 파일을 따로 두지 않고 SVG 를 그대로 심는다.
     제목 옆 로고와 **같은 곳(build.py 의 LOGO_SVG)** 에서 온다. -->
<link rel="icon apple-touch-icon" href="__ICON__">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=42dot+Sans:wght@300..800&display=swap"
      rel="stylesheet">
<style>
:root {
  --bg:#0f1419; --fg:#ffffff; --a1:#F0435A; --a2:#5B9BD5; --a3:#FFB020;
  --panel:#161d24; --line:#243039; --mute:#93a4b1; --ok:#7FD1A4;
}
* { box-sizing:border-box; }
body {
  margin:0; padding:32px 28px 80px;
  background:var(--bg); color:var(--fg);
  font-family:'42dot Sans','Noto Sans JP','Yu Gothic','Meiryo',
              'Malgun Gothic',sans-serif;
  font-size:20px; line-height:1.55;
  -webkit-font-smoothing:antialiased;
}
.wrap { max-width:1680px; margin:0 auto; }
.topline {
  font-size:19px; color:var(--mute); margin:0 0 10px; padding:9px 16px;
  background:var(--panel); border:1px solid var(--line); border-radius:8px;
  border-left:5px solid var(--a1); display:inline-block;
}
.topline b { color:var(--fg); }
h1 { font-size:38px; font-weight:800; margin:0 0 6px; letter-spacing:-.5px;
     display:flex; align-items:center; gap:12px; flex-wrap:wrap; }
h1 .jp { color:var(--a3); }
h1 .byline { font-size:20px; font-weight:600; color:var(--mute); letter-spacing:0; }
/* 투구 아이콘 — 파비콘과 **같은 그림**. 둘 다 build.py 의 LOGO_SVG 에서 온다.
   예전에는 같은 SVG 를 두 곳에 손으로 붙여 넣었더니 한쪽만 고쳐져 달라졌다. */
h1 .mark {
  width:52px; height:52px; flex:0 0 auto; border-radius:12px;
  background:url("__ICON__") center/contain no-repeat;
}
h2 {
  font-size:26px; font-weight:700; margin:52px 0 14px;
  padding-left:14px; border-left:6px solid var(--a3);
}
h2 .n { color:var(--a3); margin-right:10px; }
.sub { color:var(--mute); font-size:20px; margin:0 0 4px; }
.meta { color:var(--mute); font-size:18px; font-weight:400; }

.cards { display:flex; flex-wrap:wrap; gap:16px; margin:18px 0 8px; }
.card {
  background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:16px 22px; min-width:190px;
}
.card .k { color:var(--mute); font-size:18px; }
.card .v { font-size:30px; font-weight:800; color:var(--a1); }
.card .v.sm { font-size:22px; }

/* ── 시장 탭 ───────────────────────────────────────────────── */
/* --mk 는 시장 강조색. markets.py 가 유일한 출처고 여기로 흘러온다. */
__MKTCSS__
/* 국기. 이모지가 아니라 그림이다 — 윈도우는 국기 이모지를 못 그린다. */
.fl {
  display:inline-block; width:1.42em; height:1em; vertical-align:-.14em;
  border-radius:2px; background:center/100% 100% no-repeat;
  box-shadow:0 0 0 1px rgba(255,255,255,.14) inset;
}
__FLAGCSS__
.gl { font-size:20px; line-height:1; }
.note {
  background:#1a2129; border:1px solid var(--line); border-left:5px solid var(--a3);
  border-radius:8px; padding:14px 20px; margin:14px 0; color:#c9d6e0; font-size:19px;
}


/* 월매출 비교: 기업 × 공통 24개월. 다른 섹션의 스타일과 독립적이다. */
.mnboard { --mn-company:250px; --mn-cap:84px; border:1px solid #455873; border-radius:12px; overflow:auto; max-height:820px; background:#0c1521; scrollbar-color:#708caf #1a273a; }
.mnmatrix { width:100%; min-width:2250px; table-layout:fixed; border-spacing:0; font-size:16px; font-variant-numeric:tabular-nums; }
.mnmatrix th,.mnmatrix td { padding:0; border-right:1px solid #314156; border-bottom:1px solid #3b4b60; text-align:center; height:82px; font-size:16px; }
.mnmatrix thead th { position:sticky; top:0; z-index:3; background:#263d58; color:#f1f6ff; font-weight:750; height:78px; font-size:16px; line-height:1.65; border-bottom:3px solid #789bc6; }
.mnmatrix th:first-child { position:sticky; left:0; z-index:2; background:#182a3e; text-align:left; border-right:2px solid #6a829f; }
.mnmatrix thead th:first-child { z-index:4; background:#263d58; padding:0 18px; }
.mnmatrix .mncompany { display:block; width:100%; padding:15px 18px; text-align:left; background:transparent; border:0; color:#f4f8ff; cursor:pointer; font:inherit; font-size:18px; line-height:1.4; font-weight:800; }
.mncompany small { display:flex; align-items:center; gap:9px; margin-top:9px; color:#abc0d8; font-size:13px; font-weight:500; }
.mncompany .mnticker { display:inline-block; padding:3px 7px; background:#314b68; border:1px solid #6482a5; border-radius:5px; color:#fff; font-size:14px; font-weight:800; letter-spacing:.5px; }
.mncompany .mnmeta { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.mnmatrix .mncapcell,.mnmatrix .mncaphead { position:sticky; left:var(--mn-company); z-index:2; }
.mnmatrix .mncoverage,.mnmatrix .mncoverhead { position:sticky; left:calc(var(--mn-company) + var(--mn-cap)); z-index:2; }
.mnmatrix thead .mncaphead,.mnmatrix thead .mncoverhead { z-index:5; }
.mnmatrix .mnsort { display:block; width:100%; min-height:78px; padding:5px 2px; border:0; background:transparent; color:inherit; font:inherit; font-weight:inherit; cursor:pointer; }
.mnmatrix .mncapcell { color:#e4edfc; background:#18283c; font-size:17px; font-weight:750; white-space:nowrap; border-right:2px solid #536984; }
.mnmatrix .mncoverage { color:#b9cde5; background:#152336; font-size:15px; border-right:3px solid #8298b4; }
.mncoverage strong { color:#edf5ff; font-size:17px; }.mncoverage small { display:block; font-size:12px; color:#9eb4cf; margin-top:5px; }
.mnmatrix thead .mncaphead { background:#21344e; border-right:2px solid #536984; }
.mnmatrix thead .mncoverhead { background:#1c2e46; border-right:3px solid #8298b4; }
.mnmatrix .mnlatestcol { position:sticky; right:0; z-index:2; font-weight:900; border-left:3px solid #a8caff; box-shadow:none; }
.mnmatrix thead .mnlatestcol { z-index:4; background:#426b9f !important; color:#fff; }
.mnmatrix .mnyear { border-left:2px solid #718aaa; }
.mnmatrix .mncell { width:100%; height:100%; min-height:82px; padding:0 5px; background:transparent; border:0; color:inherit; font:inherit; font-weight:700; cursor:pointer; white-space:nowrap; }
.mnmatrix .mnlatestcol .mncell { font-weight:900; font-size:18px; }
.mnmatrix button:hover { background:#ffffff0c; }
.mnmatrix button:focus-visible { outline:2px solid #96baff; outline-offset:-3px; }
.mnsummary { display:flex; justify-content:space-between; gap:14px; flex-wrap:wrap; color:#b1c3d9; font-size:15px; line-height:1.7; margin:0 0 16px; }
.mnsummary b { color:#f2f7ff; }
.mnsummary .mnup { color:#ffaaa5; }.mnsummary .mndown { color:#72d8bd; }
.mnscrollhint { color:#b4c9e5; font-size:14px; margin:0 0 12px; }
.mnnews { display:flex; align-items:center; gap:6px 12px; flex-wrap:wrap; border:1px solid #33465f; border-left:3px solid #e8b04a; border-radius:8px; background:#101b2a; padding:7px 12px; margin:0 0 14px; font-size:13px; color:#b1c3d9; }
.mnnews > b { color:#e8b04a; white-space:nowrap; }
.mnnews button { background:none; border:0; padding:0; font:inherit; color:#dce7f5; cursor:pointer; white-space:nowrap; }
.mnnews button:hover { text-decoration:underline; }
.mnnews .mnnewsd { color:#8ea3bd; margin-right:4px; }
.mnnews .mnnewsmore { color:#e8b04a; border:1px solid #5a4a2a; border-radius:999px; padding:1px 9px; }
.mnnews.open { align-items:flex-start; }
.mnnews.open .mnnewslist { display:grid; grid-template-columns:repeat(auto-fill,minmax(210px,1fr)); gap:4px 14px; width:100%; }
.mnnews.open .mnnewslist > span { display:none; }
.mnnews.open .mnnewslist button { text-align:left; overflow:hidden; text-overflow:ellipsis; }
.mnnewslist { display:contents; }
.mnmatrix tr.mnflash > * { animation:mnflash 2.6s ease-out; }
@keyframes mnflash { 0%,40% { box-shadow:inset 0 0 0 9999px rgba(232,176,74,.28); } 100% { box-shadow:none; } }
.mnfoot { color:#a7bad1; font-size:14px; margin-top:10px; }
.mnbar { display:flex; align-items:center; gap:20px; border-bottom:1px solid #293747; margin-bottom:14px; }
.mnbar button { padding:12px 0; border:0; border-bottom:2px solid transparent; background:none; color:#899fb9; font:inherit; cursor:pointer; }
.mnbar button[aria-selected="true"] { color:#dce9ff; border-bottom-color:#93b6ff; font-weight:700; }
.mnbar select { margin-left:auto; background:#111d2b; color:#d3deec; padding:6px; border:1px solid #34445b; border-radius:4px; }
.mnaudit { width:100%; border-collapse:collapse; font-size:16px; }
.mnaudit th,.mnaudit td { padding:12px; border-bottom:1px solid #293747; text-align:left; }
.mnaudit th { color:#adc7e5; }.mnaudit td { color:#9eafc2; }
.mnaudit button { background:none; border:0; color:#dce9fb; font:inherit; cursor:pointer; }

@media(max-width:700px) {
  .mnmatrix .mncompany { font-size:13px; padding:8px 5px; }
  .mncompany small { flex-wrap:wrap; gap:3px; font-size:10px; }
  .mncompany .mnticker { font-size:11px; padding:2px 4px; }
  .mnmatrix .mncapcell,.mnmatrix .mncoverage,.mncoverage strong { font-size:12px; }
  .mnmatrix thead .mncaphead,.mnmatrix thead .mncoverhead { font-size:12px; }
  .mnmatrix thead th:first-child { padding:0 5px; font-size:13px; }
  .mnmatrix .mnlatestcol { position:static; }
  .mnmatrix thead .mnlatestcol { position:sticky; right:auto; z-index:3; }
}

/* ── 월매출(月次) ────────────────────────────────────────────── */
/* **여러 종목을 한눈에 두루 본다.** 처음엔 한 종목이 한 줄을 다 쓰는 큰 카드로
   냈는데, 회원님이 "하나하나 차트랑 글씨가 너무 크다, 여러 종목 다 두루 보고
   싶다"고 하셨다. 그래서 격자로 바꿔 한 화면에 여남은 장이 들어가게 했다.
   막대 위의 숫자도 뺐다 — 최신값은 카드 머리에 있고, 나머지는 **모양**으로
   읽는 것이 이 격자의 목적이다(하나하나 짚어 볼 때는 막대에 손을 얹으면 뜬다). */
/* **업종별로 묶어 세 장씩 늘어놓는다.** 회원님이 보내 주신 대만 월매출 화면과
   같은 꼴이다 — 묶음 머리에 종목 수와 합계, 카드마다 코드·이름·업종·시총,
   그 아래 최신월 수치와 전년비, 막대 그림, 맨 아래 한 줄짜리 사업 설명.
   한 종목이 한 줄을 다 쓰던 큰 카드도, 이름만 빽빽하던 작은 카드도 아니다. */
.board .up { color:#ff5c5c; } .board .dn { color:#4c9aff; }
.mn { display:flex; flex-direction:column; gap:22px; }
.mgrp > h3 { font-size:20px; font-weight:800; margin:0 0 10px;
             border-left:4px solid var(--a2); padding-left:10px; }
.mgrp > h3 em { font-style:normal; color:#d8b877; font-size:16px;
                font-weight:600; margin-left:8px; }
.mgrid { display:grid; grid-template-columns:repeat(auto-fill, minmax(430px, 1fr));
         gap:12px; grid-auto-flow:dense; }
/* **그림이 있는 카드는 한 줄을 통째로 쓴다.** 달마다 이름표와 숫자를 적으려면
   한 달에 42px 가 필요하고, 서른세 달이면 1,400px 다 — 석 장씩 늘어놓으면
   그 숫자가 다시 안 보인다. 수치가 없는 카드는 그대로 여러 장씩 늘어선다
   (`dense` 가 그 자리를 메운다). */
.mcard.wide { grid-column:1 / -1; }
.mcard { border:1px solid var(--line); border-radius:11px; background:var(--panel);
         padding:11px 14px 9px; display:flex; flex-direction:column; }
.mcard.hit { cursor:pointer; }
.mcard.hit:hover { border-color:#2f4457; }
.mhd { display:flex; align-items:baseline; gap:7px; white-space:nowrap; }
.mhd .mc { color:#8fb8dc; font-weight:700; font-size:16px;
           font-variant-numeric:tabular-nums; }
.mhd .mnm { font-weight:800; font-size:18px; overflow:hidden;
            text-overflow:ellipsis; }
.mhd .morig { color:var(--mute); font-size:14px; overflow:hidden;
              text-overflow:ellipsis; border-bottom:1px dotted #3a4a59; }
.msub { color:var(--mute); font-size:14px; margin:1px 0 6px; }
/* 수치가 공시가 아니라 기사에서 온 회사임을 적는다 — 출처를 감추지 않는다. */
.msrc { color:var(--mute); border:1px solid var(--line); border-radius:4px;
        padding:0 4px; font-size:12px; }
/* 최신월 한 줄 — 왼쪽에 값, 오른쪽에 전년비·전월비. 큰 글자는 이 둘뿐이다. */
.mstat { display:flex; align-items:flex-end; justify-content:space-between;
         background:#111a21; border-radius:8px; padding:6px 10px; }
.mstat .v { font-size:24px; font-weight:800; color:#8fb8dc; line-height:1.1;
            font-variant-numeric:tabular-nums; }
.mstat .k { color:var(--mute); font-size:12px; }
.mstat .r { text-align:right; }
.mstat .r b { font-size:19px; font-variant-numeric:tabular-nums; }
.mstat .up { color:#e2857f; } .mstat .dn { color:#6fd39b; }
.mchart { display:block; width:100%; height:auto; margin:4px 0 2px; }
/* **막대 색은 카드 위 큰 숫자와 같은 규칙이다.** 전에는 거꾸로였다 —
   같은 카드에서 「-1.3%」는 초록인데 그 달 막대는 빨강이었다. 오른 달이
   빨강, 내린 달이 초록(한국·일본 관례). 금액 막대는 그대로 파랑이다. */
.mchart .bar { fill:#3b7fc4; } .mchart .bar.y { fill:#b8635d; }
.mchart .bar.yn { fill:#4e9b74; }
/* 전년 수치에서 되짚은 달 — 회사가 낸 두 값의 몫이라 옅게 그린다. */
.mchart .bar.back { fill:#3b7fc4; opacity:.45; }
.mchart .ln { fill:none; stroke:#e08a4a; stroke-width:1.6; }
.mchart .ma { fill:none; stroke:#5fbf92; stroke-width:1.2; opacity:.75; }
.mchart .xl { fill:var(--mute); font-size:11.5px;
              font-variant-numeric:tabular-nums; }
/* 24개월을 한 화면에 넣으므로 날짜는 두 줄(26년 / 1월)로 읽기 쉽게 적는다. */
.mchart .xl.yr { fill:#9fb0bf; font-weight:700; }
.mchart .xl.latest { fill:#e7eef5; font-weight:900; }
.mchart .yv.latest, .mchart .vl.latest { font-weight:900; }
.mchart .bar.latest { stroke:#d7e3ed; stroke-width:1.2; }
.mchart .ysep { stroke:#233240; stroke-width:1; }
.mchart .zero { stroke:#33465a; stroke-width:1; }
/* 막대 위 금액(단위는 왼쪽 위에 한 번만) · 축 아래 전년비 */
.mchart .vl { fill:#a9bfd2; font-size:12.5px; font-weight:700;
               letter-spacing:-.1px; font-variant-numeric:tabular-nums; }
.mchart .unit { fill:var(--mute); font-size:12.5px; }
/* **칸 폭에 맞춰 글자를 정한다.** 12px 로 뒀더니 「+25.3%+22.1%」처럼 옆
   글자와 붙어 도리어 안 읽혔다 — 그림은 카드 폭에 맞춰 통째로 줄어드므로
   한 달에 실제로 쓸 수 있는 가로는 42px 남짓이고, 여섯 글자가 거기 들어가려면
   10.5px 가 한계다. 넓히려면 칸이 아니라 카드를 넓혀야 한다. */
.mchart .yv { font-size:12.5px; font-weight:800; letter-spacing:-.1px;
              font-variant-numeric:tabular-nums; }
.mchart .yv.up { fill:#e2857f; } .mchart .yv.dn { fill:#6fd39b; }
.mdesc { color:#9fb0bf; font-size:14px; border-top:1px dotted #26333f;
         padding-top:6px; margin-top:auto; overflow:hidden;
         display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; }
.mft { display:flex; gap:8px; align-items:center; color:var(--mute);
       font-size:12px; padding-top:4px; white-space:nowrap; overflow:hidden; }
.mft .mpdf { color:var(--a3); text-decoration:none; border-bottom:1px dotted;
             margin-left:auto; }
.mft .mnxt { color:#d8b877; }

/* 월차 메인 화면은 **차트 미리보기가 아니라 한 줄 목록**이다.
   최신 발표일 내림차순, 같은 날에는 시총 큰 순. 차트는 상세창에서만 본다. */
.mnrows { border:1px solid var(--line); border-radius:10px; overflow:hidden; background:var(--panel); }
.mnrow {
  display:grid; grid-template-columns:105px 78px minmax(260px,1fr) 95px 120px 145px 54px;
  gap:10px; align-items:center; min-height:44px; padding:0 12px;
  border-bottom:1px solid #1f2b35; cursor:pointer; font-size:15px;
}
.mnrow:last-child { border-bottom:0; }
.mnrow:hover { background:#18232d; }
.mnrow .mdate { color:#a9b8c5; font-variant-numeric:tabular-nums; }
.mnrow .mcode { color:#8fb8dc; font-weight:800; font-variant-numeric:tabular-nums; }
.mnrow .mname { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-weight:750; }
.mnrow .mname small { color:var(--mute); font-size:12px; font-weight:400; margin-left:7px; }
.mnrow .mper, .mnrow .mcap { color:#a9b8c5; font-variant-numeric:tabular-nums; white-space:nowrap; }
.mnrow .myoy { font-weight:800; text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
.mnrow .myoy.up { color:#e2857f; } .mnrow .myoy.dn { color:#6fd39b; }
.mnrow .myoy.none { color:#657583; font-weight:500; }
.mnrow .mpdf { color:var(--a3); text-decoration:none; text-align:right; }
.mnrow .mpdf:hover { text-decoration:underline; }
.mnhead {
  display:grid; grid-template-columns:105px 78px minmax(260px,1fr) 95px 120px 145px 54px;
  gap:10px; padding:8px 12px; color:#6f8291; font-size:12px; font-weight:700;
  border-bottom:1px solid var(--line); background:#111920;
}
.mnhead span:nth-child(5) { text-align:right; }
.mnempty { color:var(--mute); padding:22px; text-align:center; }

/* 상세창 안의 월차. 전체 페이지를 잡아먹지 않게 여기에서만 큰 월별 차트를 본다. */
.mndetail { margin-top:22px; padding-top:18px; border-top:1px solid var(--line); }
.mndetail .mstat { margin:8px 0 10px; }
.mnlatest { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
            gap:10px; margin:10px 0 14px; }
.mnlatest .cell { background:#111a21; border:1px solid #22303b; border-radius:9px;
                  padding:11px 13px; min-height:66px; }
.mnlatest .lab { color:var(--mute); font-size:13px; margin-bottom:3px; }
.mnlatest .val { font-size:25px; font-weight:850; line-height:1.05;
                 font-variant-numeric:tabular-nums; }
.mnlatest .val.up { color:#e2857f; } .mnlatest .val.dn { color:#6fd39b; }
.mnlatest .src { grid-column:1/-1; color:var(--mute); font-size:12px; margin-top:-3px; }
.mnmodalchart { overflow:hidden; width:100%; padding:4px 0 0; }
.mnmodalchart .mchart { width:100%; min-width:0; max-width:100%; height:auto; }
.mnstale { color:#d8b877; font-size:13px; margin-left:8px; }
.mnquality { font-size:12px; color:#7f96a8; margin-left:8px; }
.mnquality.warn { color:#d8b877; font-weight:700; }
@media (max-width: 900px) {
  .mnrow, .mnhead { grid-template-columns:88px 64px minmax(180px,1fr) 82px 95px; }
  .mnrow .mcap, .mnrow .mpdf, .mnhead span:nth-child(6), .mnhead span:nth-child(7) { display:none; }
}
/* ── 알림 배너 ─────────────────────────────────────────────── */

/* ── 툴바 ──────────────────────────────────────────────────── */
.tools {
  display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin:14px 0;
  background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:14px 16px;
}
select, input[type=search] {
  background:#0b1015; color:var(--fg); border:1px solid var(--line);
  border-radius:8px; padding:11px 13px; font-size:19px; font-family:inherit;
}
select { max-width:230px; }
select:focus { outline:2px solid var(--a3); }
input[type=search] { width:min(420px,100%); padding:11px 16px; font-size:20px; }
input[type=search]:focus { outline:2px solid var(--a1); border-color:var(--a1); }

/* ── 종목 바로 찾기 ────────────────────────────────────────────
   아래 표의 검색칸은 **보고 있는 것 안에서** 거른다 — 탭이 미국이면 일본 회사는
   안 나오고, 규모 필터에 걸린 회사도 안 나온다. 그건 훑어볼 때 쓰는 것이다.
   여기 것은 반대다: **가진 종목 전부**에서 찾아 곧장 그 회사 창을 연다. */
.find { position:relative; margin:14px 0 6px; max-width:640px; }
.find input[type=search] { width:100%; padding:14px 18px 14px 46px; font-size:21px; }
.find .mag { position:absolute; left:16px; top:50%; transform:translateY(-50%);
             color:var(--mute); font-size:20px; pointer-events:none; }
.fqlist { position:absolute; z-index:40; left:0; right:0; top:calc(100% + 6px);
          background:var(--panel); border:1px solid var(--line); border-radius:10px;
          box-shadow:0 14px 34px rgba(0,0,0,.5); overflow:hidden; }
.fqlist[hidden] { display:none; }
.fqi { display:flex; align-items:baseline; gap:10px; padding:11px 16px; cursor:pointer;
       border-bottom:1px solid var(--line); font-size:19px; }
.fqi:last-child { border-bottom:0; }
.fqi.on, .fqi:hover { background:#1b2530; }
.fqi .fqn { font-weight:700; }
.fqi .fqc { color:var(--mute); font-size:17px; }
.fqi .fqd { margin-left:auto; color:var(--mute); font-size:17px; white-space:nowrap; }
.fqnone { padding:12px 16px; color:var(--mute); font-size:18px; }
/* ── 실적 비교(회원님 12/8) — 검색칸·고르기 단추는 맨 위 검색과 같은 꼴 ── */
.cmpfind { position:relative; max-width:640px; }
.cmpfind input[type=search] { width:100%; }
.cmpsel { display:flex; flex-wrap:wrap; gap:8px; margin:10px 0; align-items:center; }
.cmpsel .lbl { color:var(--mute); font-size:17px; margin-right:4px; min-width:40px; }
.cmpsel .dim { color:var(--mute); font-size:16px; }
.cmpsel select { font-size:17px; }
.cmpb { background:var(--panel); color:var(--fg); border:1px solid var(--line); border-radius:8px; padding:7px 13px;
        font-size:17px; cursor:pointer; }
.cmpb:hover { border-color:var(--a1); }
.cmpb.on { border-color:var(--a1); background:#1b2530; color:var(--a1); font-weight:700; }
/* 상세창 보기 단추(회원님 12/12) — 실적 그림 **위, 그림 칸 밖** 오른쪽. 캡처할 때 그림 안에 안 들어오게 따로 한 줄 */
.fintools { display:flex; justify-content:flex-end; gap:6px; margin:10px 0 4px; }
.fintools .cmpb { padding:5px 11px; font-size:14px; }
.segtools { margin:26px 0 10px; }
.cmpcards { display:flex; flex-direction:column; gap:10px; margin:10px 0; }
.cmpcard { border:1px solid var(--line); border-radius:10px; background:var(--panel); padding:10px 14px; }
.cmphd { display:flex; align-items:center; gap:8px; font-size:19px; margin-bottom:6px; }
.cmphd .dim { color:var(--mute); font-size:16px; }
.cmpx { margin-left:auto; background:none; border:1px solid var(--line); color:var(--mute); border-radius:6px; cursor:pointer; font-size:15px; padding:3px 9px; }
.cmpx:hover { color:var(--fg); border-color:var(--a1); }
.cmppair { display:inline-flex; gap:3px; margin-right:8px; }
.cmppair .cmpb + .cmpb { font-size:15px; }
.cmpgrid { display:grid; grid-template-columns:1fr; gap:2px; max-width:1000px; }
.cmpcell .finsvg .fx { fill:#d7dde4; font-weight:600; }
.cmpcell .finsvg .fx.now { fill:#fff; }
#cmpOut .finlegend { font-size:19px; color:#fff; }
.cmpcell .finhead { font-size:22px; color:#fff; font-weight:800; }   /* 세로 한 줄 — 한 번에 세로로 캡처해 돌린다(회원님 12/9) */
.cmpcell { min-width:0; }
.cmpcell .finbox { overflow:hidden; margin-bottom:0; }
.cmpcell .finsvg { min-width:0; width:100%; cursor:crosshair; touch-action:pan-y; }
.cmpcell .finhead { margin:4px 0 0; }
          border-radius:6px; cursor:pointer; touch-action:none; user-select:none; }
.cmpnote { color:var(--mute); font-size:16px; margin:6px 0 0; }
.chk {
  display:inline-flex; align-items:center; gap:8px; font-size:19px;
  cursor:pointer; user-select:none; white-space:nowrap;
}
.chk input { width:20px; height:20px; accent-color:var(--a1); cursor:pointer; }
.count { margin-left:auto; color:var(--mute); font-size:19px; }
.count b { color:var(--a1); font-size:22px; }

/* button 과 a 를 함께 받는다. 예전에는 button.btn 으로만 잡아서
   모달의 <a class="btn"> 링크가 맨 파란 글씨로 나왔다. */
.btn {
  background:#0b1015; color:var(--fg); border:1px solid var(--line);
  border-radius:8px; padding:11px 16px; font-size:19px; font-family:inherit;
  cursor:pointer; text-decoration:none; display:inline-block; line-height:1.2;
}
/* .btn 의 display 가 브라우저 기본 [hidden] 규칙을 이겨서, hidden 을 걸어도
   버튼이 그대로 보였다. 명시적으로 눌러 준다. */
.btn[hidden] { display:none; }
.btn:hover { border-color:var(--a1); color:var(--a1); }
.btn.pri { background:var(--a1); border-color:var(--a1); color:#fff; font-weight:700; }
.btn.pri:hover { filter:brightness(1.12); color:#fff; }
button.btn:disabled { opacity:.4; cursor:default; }
button.btn:disabled:hover { border-color:var(--line); color:var(--fg); }

/* ── 주 네비게이션 ─────────────────────────────────────────── */
.weeknav {
  display:flex; align-items:center; gap:14px; flex-wrap:wrap;
  background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:12px 16px; margin:14px 0;
}
.weeknav .wlabel { font-size:24px; font-weight:800; letter-spacing:-.3px; }
.weeknav .wsum { color:var(--mute); font-size:18px; }
.weeknav .spacer { margin-left:auto; }

/* 나라 고르기 — 위쪽 탭과 같은 것을 캘린더 옆에도 둔다. 주를 넘기다가
   나라를 바꾸려고 맨 위까지 올라갔다 오지 않게. 둘은 늘 같이 움직인다. */
.mpick { display:flex; gap:6px; flex-wrap:wrap; }
.mpick .mp {
  font:inherit; font-size:17px; font-weight:700; cursor:pointer;
  background:#141c24; color:var(--mute); border:1px solid var(--line);
  border-radius:999px; padding:5px 13px; line-height:1.3;
}
.mpick .mp:hover:not(:disabled) { border-color:var(--a2); color:var(--fg); }
.mpick .mp.on { background:var(--a2); border-color:var(--a2); color:#0b1116; }
.mpick .mp:disabled { opacity:.4; cursor:not-allowed; }

/* ── 주간 캘린더 ───────────────────────────────────────────── */
.cal {
  display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:14px;
  align-items:start;
}
@media (max-width:1400px) { .cal { grid-template-columns:repeat(3,minmax(0,1fr)); } }
@media (max-width:900px)  { .cal { grid-template-columns:minmax(0,1fr); } }

.day {
  background:var(--panel); border:1px solid var(--line); border-radius:10px;
  min-width:0; overflow:hidden;
}
.day.today { border-color:var(--a1); box-shadow:0 0 0 1px var(--a1) inset; }
.day.closed { opacity:.62; }
.dh {
  padding:12px 14px; border-bottom:1px solid var(--line); background:#1b232b;
  display:flex; align-items:baseline; gap:8px;
}
.dh .dow { font-size:18px; color:var(--mute); font-weight:700; }
.dh .dnum { font-size:26px; font-weight:800; }
.day.today .dh .dnum, .day.today .dh .dow { color:var(--a1); }
.dh .dcnt { margin-left:auto; font-size:18px; color:var(--mute); }
.dh .dcnt b { color:var(--a3); font-size:20px; }
.dh .todaytag {
  font-size:14px; font-weight:700; background:var(--a1); color:#fff;
  border-radius:4px; padding:2px 7px; margin-left:4px;
}
.dbody { padding:10px 10px 12px; }
.dsec {
  font-size:16px; color:var(--mute); font-weight:700; margin:6px 2px 7px;
  letter-spacing:.02em;
}
.dsec.star { color:var(--a3); }
.dsec.gap { color:#8a6d3b; font-weight:600; border-top:1px dashed #3a3222;
            padding-top:6px; margin-top:8px; }
/* 수집 전인 시장의 자리 */
.cal.none { display:block; }
.nodata {
  background:var(--panel); border:1px dashed #3a4550; border-radius:10px;
  padding:38px 26px; text-align:center; font-size:21px; color:#c9d6e0;
}
.nodata span { display:block; margin-top:10px; font-size:18px; color:var(--mute); }
.nodata b { color:var(--a3); font-weight:700; }
.empty { color:#55636e; font-size:18px; padding:16px 4px; text-align:center; }
.empty .why { display:block; color:var(--mute); font-size:17px; margin-top:4px; }

/* 종목 칩 — 왼쪽 띠 색이 시장이다. 세 시장을 한 칸에 섞어 놓아도 구분된다. */
.chip {
  display:flex; align-items:center; gap:7px; width:100%;
  background:#0f1620; border:1px solid #1e2831; border-radius:7px;
  padding:7px 9px 7px 12px; margin-bottom:5px; cursor:pointer; text-align:left;
  font-family:inherit; color:var(--fg); font-size:17px; line-height:1.3;
  box-shadow:inset 5px 0 0 0 var(--mk,transparent);
}
/* 시장 구분이 칩 색의 전부다 — 일본 빨강, 미국 파랑, 홍콩 노랑(markets.py).
   왼쪽 띠 + 코드 글자색 + 옅은 배경 틴트. 순위별 색칠은 하지 않는다. */
@supports (background: color-mix(in srgb, red 8%, black)) {
  .chip { background:color-mix(in srgb, var(--mk, #0f1620) 7%, #0f1620); }
  .chip:hover { background:color-mix(in srgb, var(--mk, #16202b) 13%, #16202b); }
}
.chip .fl { flex:0 0 auto; font-size:15px; }
/* 발표 시각 — 미국만 원본에 있다. 장전/장후는 미국 실적을 볼 때 제일 먼저 보는 값. */
.chip .tm, .tm {
  flex:0 0 auto; font-size:13px; font-weight:700; border-radius:4px;
  padding:1px 5px; white-space:nowrap;
}
.tm.pre { color:var(--a3); border:1px solid #4a3a1c; }
.tm.post { color:var(--ok); border:1px solid #24463a; }
/* 한국 시간 표기. 원본에 실제 시각이 있으면 또렷하게, 어림한 것은 흐리게. */
.tm.exact { color:var(--ok); border:1px solid #24463a; font-variant-numeric:tabular-nums; }
.tm.approx { color:var(--mute); border:1px solid var(--line); font-variant-numeric:tabular-nums; }
/* 발표가 이미 나온 것. 예정 시각보다 '나왔다'가 더 중요한 소식이라 이걸 덮어쓴다. */
.tm.ok { color:#0b1116; background:var(--ok); border:1px solid var(--ok);
         font-variant-numeric:tabular-nums; }
/* 발표일은 지났는데 수치를 아직 못 받은 것. 발표된 건 확실하므로 ✓ 를 달되,
   눌러도 볼 게 없으니 흐리게 둔다 — 진한 ✓ 와 한눈에 갈려야 한다. */
.tm.over { color:var(--ok); border:1px solid #24463a; opacity:.55; }
/* 무엇을 파는 회사인가 — 팝업 맨 위 한 줄 */
.biz {
  margin:0 0 14px; padding:12px 14px; border-radius:10px;
  background:#141c24; border-left:3px solid var(--a1);
  font-size:19px; line-height:1.55; color:var(--fg);
}
.biz.raw { border-left-color:var(--line); color:var(--mute); font-size:17px; }
.biz .tagx {
  display:inline-block; margin-right:8px; padding:1px 7px; border-radius:5px;
  background:#1e2a35; color:#8fb8dc; font-size:13px; vertical-align:1px;
}

/* 실적 브리핑 — 차트를 글로 읽어주는 칸. 부문 차트 아래 선다. */
.brief {
  margin:16px 0 6px; padding:13px 16px 11px; border-radius:10px;
  background:#141c24; border-left:3px solid var(--a3);
}
.brief h4 {
  margin:0 0 8px; font-size:18px; color:var(--a3); font-weight:700;
}
.brief h4 .tagx {
  display:inline-block; margin-left:8px; padding:1px 7px; border-radius:5px;
  background:#1e2a35; color:#8fb8dc; font-size:13px; vertical-align:2px;
}
.brief ul { margin:0; padding-left:20px; }
.brief li { font-size:18px; line-height:1.6; color:var(--fg); margin:3px 0; }
.brief li i { color:var(--mute); font-style:normal; font-size:15px; }
.brief b.up { color:var(--ok); }
.brief b.dn, .brief span.dn { color:var(--a1); }
.brief .brko { color:#dbe7f0; }

/* 칩의 시총 표기 */
.chip .cc {
  flex:0 0 auto; font-size:13px; color:#8fb8dc; font-variant-numeric:tabular-nums;
}
.chip:hover { border-color:var(--a2); background:#16202b; }
.chip .cd {
  font-size:15px; font-weight:700; color:var(--mk,#8fb8dc);
  font-variant-numeric:tabular-nums; flex:0 0 auto;
}
.chip .cn { flex:1 1 auto; min-width:0; overflow:hidden; text-overflow:ellipsis;
            white-space:nowrap; }
.chip .cq {
  flex:0 0 auto; font-size:14px; color:var(--mute); border:1px solid var(--line);
  border-radius:4px; padding:1px 5px;
}

/* 이미 실적이 나온 종목. 눌러보면 숫자가 있다는 뜻이라 눈에 띄어야 한다. */
.chip.done { border-color:#27503c; }
/* 주말에 나온 발표. 칸은 월요일에 얹었지만 실제 요일을 밝힌다 — 버크셔는
   원래 토요일 아침에 발표한다. 없는 일로 만들면 안 된다. */
.chip .we {
  flex:0 0 auto; font-size:13px; font-weight:800; border-radius:4px;
  padding:1px 5px; color:#f0b45a; border:1px solid #4a3a1c; white-space:nowrap;
}
.donetag {
  display:inline-block; background:#173026; border:1px solid #27503c; color:var(--ok);
  border-radius:5px; padding:1px 8px; font-size:15px; font-weight:700; margin-left:6px;
}
.dim { color:var(--mute); }
.dim em { font-style:normal; font-weight:700; margin-left:4px; }
.dim em.up { color:var(--ok); }
.dim em.dn { color:var(--a1); }
.more {
  width:100%; background:transparent; border:1px dashed var(--line);
  color:var(--mute); border-radius:7px; padding:7px; font-size:16px;
  cursor:pointer; font-family:inherit; margin-top:2px;
}
.more:hover { border-color:var(--a3); color:var(--a3); }

/* ── 표 ────────────────────────────────────────────────────── */
.scroll {
  max-height:640px; overflow:auto;
  border:1px solid var(--line); border-radius:10px;
}
table { border-collapse:separate; border-spacing:0; width:100%;
        font-variant-numeric:tabular-nums; }
thead th {
  position:sticky; top:0; z-index:2;
  background:#1b232b; color:#dce7ef; font-size:19px; font-weight:700;
  text-align:left; padding:13px 14px; white-space:nowrap;
  border-bottom:2px solid var(--line); cursor:pointer; user-select:none;
}
thead th:hover { color:var(--a3); }
thead th .ar { opacity:.35; font-size:15px; margin-left:5px; }
thead th.asc .ar, thead th.desc .ar { opacity:1; color:var(--a3); }
thead th.nos { cursor:default; }
thead th.nos:hover { color:#dce7ef; }
tbody td {
  padding:11px 14px; text-align:left; white-space:nowrap;
  border-bottom:1px solid #1c252d; font-size:19px;
}
tbody tr { background:#0f1419; }
tbody tr:nth-child(even) { background:#12191f; }
tbody tr:hover { background:#1d2833; }
td.code { color:#8fb8dc; font-weight:700; }
td.code.big { color:var(--a1); }
td.jp { color:var(--mute); font-size:17px; }
td.dim { color:var(--mute); font-size:18px; }
/* 기계 변환한 한글 표기는 점선을 깔아 구분한다. 마우스를 올리면 원문이 뜬다. */
.guess { border-bottom:1px dotted #3c4750; }
.qtag {
  font-size:15px; border:1px solid var(--line); border-radius:4px;
  padding:1px 6px; color:var(--mute);
}
.qtag.q4 { color:var(--a3); border-color:#4a3a1c; }

/* ── 실적 시계열 ───────────────────────────────────────────── */
#mdFin { margin-top:18px; }
/* 컨콜 탭(12/11 — 회원님이 닌텐도 예시를 보고 정한 모양 그대로). 질의응답이 있는 종목에만 탭이 붙는다. */
.mdtabs { display:flex; border-bottom:2px solid var(--line); margin:14px 0 0; }
.mdtabs[hidden], #mdCC[hidden], #mdFin[hidden] { display:none; }
.mdtabs button { background:none; border:0; border-bottom:4px solid transparent; margin-bottom:-2px; color:#b8c4d0;
  font-family:inherit; font-size:22px; font-weight:800; padding:10px 22px 12px; cursor:pointer; }
.mdtabs button.on { color:#fff; border-bottom-color:#FFCB05; }
#mdCC { margin-top:18px; }
.cclg { display:flex; gap:18px; font-size:18px; font-weight:800; margin:0 0 10px; }
.cclg i { display:inline-block; width:22px; height:16px; border-radius:4px; margin-right:7px; vertical-align:-2px; }
.cctone { width:100%; border-collapse:separate; border-spacing:6px; margin:0 -6px 6px; table-layout:fixed; }
.cctone th { font-size:18px; font-weight:800; color:#fff; text-align:left; padding:2px 6px; }
.cctone thead th { color:#c9d4dc; }
.cctone thead th:last-child { color:#FFCB05; }
.cctone thead th .q { display:block; font-size:22px; } .cctone thead th .d { display:block; font-size:16px; font-weight:700; }
.cctone thead th .now { display:inline-block; margin-left:6px; padding:0 7px; border-radius:4px; background:#FFCB05; color:#0f1419; font-size:15px; vertical-align:3px; }
.cctone th.rn { width:150px; vertical-align:middle; }
.cctone td { background:#141c24; border:1px solid var(--line); border-radius:8px; padding:9px 6px; font-size:17px; font-weight:800; color:#fff; line-height:1.3; text-align:center; vertical-align:middle; white-space:nowrap; overflow:hidden; text-overflow:clip; }
.cctone tbody tr { cursor:pointer; }
.cctone tbody tr:hover th.rn { color:#FFCB05; }
.cctone tbody tr.on th.rn { color:#0f1419; background:#FFCB05; border-radius:6px; }
.cctl { background:#131a21; border:1px solid var(--line); border-radius:10px; padding:12px 16px; margin:4px 0 14px; }
.cctl .hd { font-size:20px; font-weight:800; color:#FFCB05; margin-bottom:6px; }
.cctl .it { display:grid; grid-template-columns:62px 104px 1fr; gap:10px; align-items:start; padding:8px 0; border-top:1px solid var(--line); font-size:18px; line-height:1.6; }
.cctl .it:first-of-type { border-top:0; }
.cctl .it .q { font-weight:800; color:#c9d4dc; }
.cctl .it:first-of-type .q { color:#FFCB05; }
.cctl .it .lv { font-size:15px; font-weight:800; text-align:center; border-radius:5px; padding:2px 0; color:#fff; }
.cctl .it .s { font-weight:700; color:#fff; white-space:normal; word-break:keep-all; overflow-wrap:anywhere; }
.cctl .it.no .lv { color:#8fa0ad; }
.cctl .it.lk { cursor:pointer; } .cctl .it.lk:hover .s { color:#FFCB05; }
@media (max-width:600px) {
  .cctone th.rn { width:84px; font-size:15px; }
  .cctone td { font-size:12px; padding:8px 2px; }
  .cctl .it { grid-template-columns:48px 1fr; } .cctl .it .lv { grid-column:2; justify-self:start; padding:2px 8px; } .cctl .it .s { grid-column:1 / -1; }
}
.cctone .tg, .cctl .lv.tg { background:#5B9BD5; border-color:#5B9BD5; }
.cctone .tn, .cctl .lv.tn { background:#35597a; border-color:#35597a; }
.cctone .tw, .cctl .lv.tw { background:#1d2c3a; border-color:#1d2c3a; }
.cctone td.tx { background:transparent; border-color:transparent; color:#8fa0ad; font-weight:700; }
.ccflow, .ccsum { background:#1b232c; border-left:4px solid #FFCB05; border-radius:10px; padding:12px 16px; margin:8px 0 22px; font-size:19px; font-weight:700; line-height:1.65; }
.ccflow b { color:#FFCB05; }
.ccsum { margin:0 0 16px; padding:14px 18px; }
.ccsum .lb { font-size:17px; font-weight:800; color:#FFCB05; margin-bottom:4px; }
.ccsum p { margin:0; font-size:22px; font-weight:800; line-height:1.6; }
.ccevt, .ccchips { display:flex; gap:8px; flex-wrap:wrap; margin:0 0 14px; }
.ccevt button { font-family:inherit; font-size:18px; font-weight:800; padding:8px 14px; border-radius:8px;
  background:#0b1015; color:#c9d4dc; border:1px solid var(--line); cursor:pointer; }
.ccevt button.on { border-color:#FFCB05; color:#0f1419; background:#FFCB05; }
.ccevp[hidden], .ccqa[hidden] { display:none; }
/* 실적 콜 | 콘퍼런스 (12/28) */
.ccmode { display:flex; margin:0 0 16px; }
.ccmode button { font-family:inherit; font-size:18px; font-weight:800; padding:8px 22px; border:1px solid var(--line); background:#131a21; color:#b8c4d0; cursor:pointer; }
.ccmode button + button { border-left:0; }
.ccone + .ccone { border-top:2px solid var(--line); margin-top:32px; padding-top:26px; }
.ccmode button.on { color:#0f1419; background:#FFCB05; border-color:#FFCB05; }
.ccchips { margin:4px 0 12px; }
.ccchips button { font-family:inherit; font-size:18px; font-weight:700; padding:6px 13px; border-radius:20px;
  background:#0b1015; color:#c9d4dc; border:1px solid var(--line); cursor:pointer; }
.ccchips button.on { background:#FFCB05; color:#0f1419; border-color:#FFCB05; }
.ccqa { border:1px solid var(--line); border-radius:10px; padding:14px 16px; margin:0 0 12px; background:#131a21; scroll-margin-top:10px; }
.ccqa.flash { border-color:#FFCB05; }
.ccqa .qhd { display:flex; gap:10px; align-items:center; margin-bottom:8px; }
.ccqa .qn { font-size:22px; font-weight:800; color:#FFCB05; }
.ccqa .tp { font-size:16px; font-weight:800; padding:2px 9px; border-radius:5px; background:#1e2a35; color:#9cc6ee; }
.ccqa .turn { display:grid; grid-template-columns:62px 1fr; gap:12px; margin:8px 0; }
.ccqa .tag { display:inline-block; text-align:center; font-size:16px; font-weight:800; border-radius:5px; padding:3px 0; height:fit-content; }
.ccqa .tag.q { background:#1e3346; color:#9cc6ee; } .ccqa .tag.a { background:#3a3214; color:#FFCB05; }
.ccqa .tx { font-size:19px; line-height:1.65; }
.ccqa .tx mark, .ccquo mark { background:rgba(255,203,5,.2); color:#FFCB05; font-weight:800; padding:1px 4px; border-radius:0; -webkit-box-decoration-break:clone; box-decoration-break:clone; }
.ccqa .seg + .seg { margin-top:10px; }
.ccqa .spk { display:inline-block; font-size:16px; font-weight:800; color:#0f1419; background:#9cc6ee; border-radius:5px; padding:1px 9px; margin-bottom:4px; }
.cchd { font-size:18px; font-weight:800; color:#FFCB05; margin:2px 0 8px; }
.ccquo { display:grid; gap:10px; margin:4px 0 18px; }
.ccquo .qc { background:#1b232c; border-left:6px solid #5B9BD5; border-radius:10px; padding:14px 18px; }
.ccquo .qc[data-n] { cursor:pointer; } .ccquo .qc[data-n]:hover { outline:2px solid #FFCB05; }
.ccquo .qc.y { border-left-color:#FFCB05; } .ccquo .qc.r { border-left-color:#ED7D31; }
.ccquo .hd { display:flex; gap:10px; align-items:center; margin-bottom:6px; }
.ccquo .tg { font-size:16px; font-weight:800; padding:2px 10px; border-radius:5px; background:#5B9BD5; color:#0f1419; }
.ccquo .qc.y .tg { background:#FFCB05; } .ccquo .qc.r .tg { background:#ED7D31; }
.ccquo .hd b { font-size:19px; font-weight:800; color:#fff; }
.ccquo .qt { font-size:22px; font-weight:800; line-height:1.6; color:#fff; }
.ccquo .by { font-size:17px; font-weight:800; color:#9cc6ee; margin-top:6px; }
.cccore { display:grid; gap:8px; margin:0 0 20px; }
.cccore .it { display:grid; grid-template-columns:minmax(0, 300px) 1fr; gap:14px; align-items:baseline; background:#161d25; border:1px solid var(--line); border-left:6px solid #5B9BD5; border-radius:8px; padding:10px 14px; }
.cccore .it.g { border-left-color:#FFCB05; } .cccore .it.w { border-left-color:#ED7D31; }
.cccore .it b { font-size:20px; font-weight:800; color:#fff; } .cccore .it span { font-size:18px; font-weight:700; color:#fff; line-height:1.55; }
.cccore .it.g b { color:#FFCB05; } .cccore .it.w b { color:#ED7D31; }
@media (max-width:600px) { .cccore .it { grid-template-columns:1fr; gap:2px; } .ccquo .qt { font-size:19px; } }
.ccqa .who { font-weight:800; color:#fff; margin-bottom:2px; } .ccqa .turn:first-of-type .tx { font-weight:700; color:#dbe7f0; }
.ccsrc { background:#141c24; border-left:3px solid var(--a2); border-radius:10px; padding:12px 16px; margin:16px 0 0; font-size:18px; line-height:1.7; }
.ccsrc a { color:#9cc6ee; font-weight:700; margin-right:12px; }
.finnote { color:var(--mute); font-size:17px; margin:10px 0 0; }
.finwrap { border-top:1px solid var(--line); padding-top:14px; }
.fcwrap { display:inline-block; max-width:100%; overflow-x:auto; margin:0 0 16px;
          border:1px solid var(--line); border-radius:10px; }
.fctab { border-collapse:collapse; font-size:16px; font-variant-numeric:tabular-nums; }
.fcbox { display:inline-block; max-width:100%; }
.fccap { text-align:right; margin:0 0 10px; }
/* 시가총액은 상자로 — 회원님(10/30): "네모라도 쳐서 더 잘 보이게". 색은 PER 줄과 같은 금색. */
.fccap .capbox { display:inline-flex; align-items:baseline; gap:8px; padding:6px 14px; font-size:14px; font-weight:600;
  color:#ffd98a; background:rgba(255,176,32,.10); border:1.5px solid rgba(255,176,32,.55); border-radius:10px; }
.fccap b { color:#fff; font-size:22px; font-weight:800; letter-spacing:-.2px; }
.fcbox .fcwrap { display:block; }
/* 주요 주주 표 — 연간 표 오른쪽(회원님 12/13). 좁으면 아래로 내려간다. */
.fcrow { display:flex; flex-wrap:nowrap; align-items:flex-end; gap:0 16px; }   /* 옆에 — 밑으로 내리지 않는다(12/14 회원님 "옆에 하라니까") */
.fcrow > .fcbox { flex:0 0 auto; }
.fcrow > .hdbox { flex:1 1 0; min-width:0; }
/* 칸 높이·윗선을 연간 표와 맞춘다(12/14 회원님 "왜 저렇게 다 제각각이야") — 머리 52px · 줄 37px, 시가총액 상자만큼 내려 표 윗선을 같게 */
.fcrow:has(.fccap) { align-items:flex-start; }
.fcrow:has(.fccap) > .hdbox { margin-top:59px; }
.fcrow .hdtab th, .fcrow .hdtab td { padding-top:0; padding-bottom:0; }
.fcrow .hdtab thead tr { height:52px; }
.fcrow .hdtab tbody tr { height:37px; }
.fcrow .hdtab { width:100%; table-layout:fixed; }
.fcrow .hdtab col.c1 { width:auto; } .fcrow .hdtab col.c2 { width:150px; } .fcrow .hdtab col.c3 { width:72px; }
.fcrow .hdtab tbody th { overflow:hidden; text-overflow:ellipsis; }
@media (max-width:760px) { .fcrow { flex-wrap:wrap; } .fcrow > .hdbox { flex-basis:100%; } }
.hdbox { margin:0 0 16px; }
.hdwrap { border:1px solid var(--line); border-radius:10px; overflow:hidden; }
.hdtab { border-collapse:collapse; font-size:16px; font-variant-numeric:tabular-nums; }
.hdtab th,.hdtab td { padding:7px 11px; white-space:nowrap; background:#141c24; }
.hdtab thead th { background:#22384c; color:#a9bccb; font-weight:600; font-size:13px; text-align:right; }
.hdtab thead th:first-child { text-align:left; }
.hdtab tbody tr + tr > * { border-top:1px solid #1f2a33; }
.hdtab tbody th { text-align:left; color:var(--fg); font-weight:600; background:#18222b; }
.hdtab tbody th small { margin-left:8px; font-size:12px; color:#ffd98a; font-weight:600; }
.hdb { text-align:right; }
.hdb > span { display:inline-flex; align-items:center; gap:8px; }
.hdbar { display:inline-block; width:64px; height:12px; background:#1f2a33; }   /* 네모 막대 — 다른 차트와 같게(12/14 "둥글면 AI 냄새") */
.hdbar i { display:block; height:100%; background:#5B9BD5; }
.hdb b { min-width:52px; text-align:right; font-weight:700; color:#fff; }
.hdd { text-align:right; font-weight:700; font-size:15px; }
.hdd.up { color:#ff6b6b; } .hdd.dn { color:#5ea8ff; } .hdd.na { color:#4a5866; font-weight:400; }
.hdd.nw { color:#ffd98a; font-size:13px; }
.hdtab tr.hdf > * { background:rgba(255,203,5,.08); }
.hdtab tr.hdf th { color:#FFCB05; border-left:3px solid #FFCB05; }
.hdtab tr.hdf .hdbar i { background:#FFCB05; }
.hdtab tr.hdmg > * { border-top:1px solid #3a4a58; } .hdtab tr.hdmg th { color:#9fd0a0; } .hdtab tr.hdmg .hdbar i { background:#6fbf73; }
.hdtab th.hdm { cursor:help; text-decoration:underline dotted rgba(255,203,5,.6); text-underline-offset:4px; }
.hdtip { display:none; position:fixed; z-index:9999; max-width:340px; padding:10px 12px; background:#0f161d; border:1px solid #FFCB05;
  color:var(--fg); font-size:13px; line-height:1.6; box-shadow:0 6px 18px rgba(0,0,0,.5); pointer-events:none; }
.hdtip b { display:block; color:#FFCB05; font-size:14px; margin-bottom:4px; }
.hdtip table { border-collapse:collapse; margin:0; width:auto; background:none; } .hdtip td { padding:1px 0; font-size:13px; border:0 !important; background:none !important; line-height:1.6; } .hdtip td + td { padding-left:16px; text-align:right; font-weight:700; color:#fff; font-variant-numeric:tabular-nums; }
.hdnote { margin-top:6px; font-size:12px; color:#8fa7ba; text-align:right; }
.rtseg { margin:14px 0 4px; border:1px solid var(--line); border-radius:10px; overflow:hidden; display:inline-block; }
.rtseg table { border-collapse:collapse; font-size:16px; font-variant-numeric:tabular-nums; }
.rtseg th, .rtseg td { padding:7px 16px; text-align:right; white-space:nowrap; }
.rtseg thead th { background:#22384c; color:#a9bccb; font-weight:600; font-size:13px; }
.rtseg tbody tr { background:#141c24; }
.rtseg tbody tr + tr > * { border-top:1px solid #1f2a33; }
.rtseg tbody th { text-align:left; color:#dfe8ef; font-weight:600; background:#18222b; }
.rtseg td.up { color:#ff6b6b; font-weight:700; } .rtseg td.dn { color:#5fb3ff; font-weight:700; }
.rtseg .rtnote { font-size:12px; color:var(--mute); padding:6px 16px 8px; background:#141c24; text-align:left; }
.fctab tr,.fctab th,.fctab td { background:transparent; }
.fctab th,.fctab td { padding:7px 16px; text-align:right; white-space:nowrap;
                     font-size:16px; line-height:1.4; height:auto; border:0; }
.fctab thead th { background:#22384c !important; color:#a9bccb; font-weight:600;
                  font-size:13px; line-height:1.3; padding:8px 16px; vertical-align:bottom;
                  border-bottom:2px solid #3a5a76; }
.fctab thead th:first-child { text-align:left; font-weight:400; font-size:12px; }
.fctab thead th b { display:block; color:var(--fg); font-size:15px; }
.fctab thead th small { display:block; font-weight:400; font-size:12px; color:#8fa7ba; }
.fctab tbody tr { background:#141c24 !important; }
.fctab tbody tr + tr > * { border-top:1px solid #1f2a33; }
.fctab tbody th { text-align:left; color:var(--mute); font-weight:600; background:#18222b !important;
                  border-right:1px solid #243039; }
.fctab tbody td { color:var(--fg); }
.fctab tbody td.na { color:#4a5866; }
.fctab tr.gap > * { border-top:1px solid #2f4252 !important; }
.fctab tr.per > * { background:rgba(255,176,32,.09) !important; border-top:1px solid rgba(255,176,32,.35) !important;
                    border-bottom:1px solid rgba(255,176,32,.35); }
.fctab tr.per th { color:var(--a3); border-left:3px solid var(--a3); }
.fctab tr.per td { color:#ffe2a8; font-weight:600; }
.fctab tr.per td.cur { background:rgba(255,176,32,.17) !important; color:#fff; font-weight:800; }
.fctab .cur { background:rgba(91,155,213,.10) !important; }
.fctab thead th.cur { background:#2b5578 !important; box-shadow:inset 0 3px 0 var(--a2); }
.fctab thead th.cur b { color:#9cc6ee; }
.fctab td.cur { font-weight:700; }
.fctab .pst b { color:#c9d4dc; }
.prnote { color:#e8c46a; }
.prnote a { color:#e8c46a; }
.finhead { font-size:25px; font-weight:800; color:#fff; margin-bottom:10px; }   /* 회원님 12/9: 제목·범례를 크게 */
.finhead .warn { color:var(--a3); font-weight:600; font-size:18px; margin-left:10px; }
.finhead.sub { margin-top:22px; }
.finhead .dim { font-weight:600; font-size:19px; color:#b8c4d0; margin-left:8px; }
/* 어디까지 발표된 건지. X축 맨 오른쪽 눈금과 같은 값이다. */
.finhead .now {
  margin-left:10px; font-size:18px; font-weight:800; color:var(--a2);
  border:1px solid #2b4a63; background:#12212c; border-radius:5px; padding:1px 9px;
}
/* 분기가 스무 개 넘으면 900px 로는 숫자가 겹친다. 그림을 제 폭대로 그리고
   좁으면 이 칸 안에서만 옆으로 밀리게 한다 — 페이지 전체가 밀리면 안 된다. */
.finbox { overflow-x:auto; overflow-y:hidden; margin-bottom:6px; }
.finsvg { height:auto; display:block; min-width:880px; }
body:not(.ph) .md .finsvg { max-width:900px; min-width:0; }
/* 선 끝 이름표 자리만큼 넓게 그린 Breakdown 그림 — 배율을 위 실적 그림과 같게 해 분기 줄을 맞춘다(12/11) */
.finsvg.endlab { min-width:calc(880px * var(--k)); }
body:not(.ph) .md .finsvg.endlab { max-width:calc(900px * var(--k)); min-width:0; }   /* 회원님 12/9: 캡처해 폰으로 봐도 한눈에 — 살짝 좁게 */
.finsvg .fb { fill:#5B9BD5; }
.finsvg .fl { fill:none; stroke-width:2.2; }
.finsvg .fl.opm { stroke:#ED7D31; }
.finsvg .fl.gpm { stroke:#A9B3BD; }   /* GPM — 회색(회원님 12/21: 노랑은 마우스 올림·가이던스·최신값에 이미 쓴다) */
.finsvg .dot.gpm { fill:#A9B3BD; }
.finsvg .vn.gpm { fill:#A9B3BD; }
.finsvg .fx.gpm { fill:#A9B3BD; }
.finsvg .fend { font-size:17px; font-weight:800; paint-order:stroke; stroke:#0f1419; stroke-width:3px; }   /* 선 끝 이름표 */
.finsvg .fend { cursor:pointer; }
.finlegend .fintg { cursor:pointer; user-select:none; }
.finlegend .fintg.off { opacity:.35; text-decoration:line-through; }
.finsvg .fend.rev { fill:#7fb5e6; } .finsvg .fend.gpm { fill:#A9B3BD; } .finsvg .fend.opm { fill:#ED7D31; }
.finsvg .fl.yoy { stroke:#5B9BD5; }
.finsvg .dot { stroke:#0f1419; stroke-width:1.2; }
/* 한 줄 강조(회원님 12/11): 범례나 선에 올리면(폰은 누르면) 그 줄만 진하게, 나머지는 흐리게 */
.segwrap.hl .finsvg .sl > * { transition:opacity .12s; }
.segwrap.hl .finsvg .sl:not(.on) > :not(.qon) { opacity:.12; }
/* 강조한 줄은 숨긴 숫자까지 전부, 짚은 분기 숫자는 흐린 줄이어도 또렷하게(회원님 12/15) */
.segwrap.hl .finsvg .sl.on .vh { display:inline; }
.segwrap.hl .finsvg .sl.on .vc:not(.qon) { transform:translate(var(--x), var(--y)); }
.segwrap.hl .finsvg .sl.on path { stroke-width:4.5; }
.finsvg .dot.opm { fill:#ED7D31; }
/* 분기 짚기(12/15) — 숨긴 숫자는 그 분기를 짚을 때만 */
.finsvg .vh { display:none; pointer-events:none; }
.finsvg .vh.qon { display:inline; }
.finsvg .qhide { visibility:hidden; }
.finsvg .qtop { pointer-events:none; }
.finsvg .qband { fill:rgba(255,255,255,.07); pointer-events:none; }
.finsvg circle.dot.qon { r:6.5px; stroke:#ffffff; stroke-width:2; }
.finsvg rect.fb.qon { fill:#FFCB05; }
.finsvg .dot.yoy { fill:#5B9BD5; }
.finsvg .fz { stroke:#28323c; }
.finsvg .fzero { stroke:#4a5661; }
.finsvg .fx { fill:#c3ccd6; font-size:14px; }   /* 축 글씨 — 회색이 흐려 안 읽힌다(회원님 12/9) */
.finsvg .fx.opm { fill:#c98a4e; }
/* 맨 오른쪽 = 가장 최근 발표 분기. 어디까지 나온 건지 한눈에 보이게 표시한다. */
.finsvg .fx.now { fill:var(--fg); font-weight:800; }
/* 막대와 점에 붙는 숫자. 이게 이 그림의 요점이다 — 모양만 보고 값을 짐작하게
   두지 않는다. 색은 각 계열과 맞춘다. */
/* 막대와 점에 붙는 숫자. 서로 겹쳐도 읽히도록 바탕색 테두리를 두른다 —
   테두리를 글자 아래에 깔아야(paint-order) 획이 굵어 보이지 않는다. */
.finsvg .vn {
  font-size:14px; font-weight:800; font-variant-numeric:tabular-nums; text-rendering:geometricPrecision;
  stroke:#0b0f14; stroke-width:3.5px; stroke-linejoin:round;
  paint-order:stroke fill;
}
.finsvg .vn.rev { fill:#ffffff; }   /* 매출 숫자 — 푸르스름한 흰색이 흐려 보여 순백으로(12/9) */
/* 쌓은 막대 조각 안에 적는 숫자. 조각 색이 다 다르니 흰 글씨에 어두운 테두리. */
.finsvg .vn.seg { fill:#ffffff; stroke:rgba(0,0,0,.6); stroke-width:3px; font-size:13px; }
.finsvg .vn.opm { fill:#ED7D31; }
.finsvg .vn.yoy { fill:#a9d2f5; }
.finlegend { display:flex; gap:20px; flex-wrap:wrap; font-size:20px; font-weight:700; color:#e6edf3;
             align-items:center;
             margin-top:6px; align-items:center; }
.finlegend .lg::before { content:'■'; margin-right:4px; color:var(--c, inherit); }
.finlegend .rev::before { color:#5B9BD5; }
.finlegend .opm::before { color:#ED7D31; }
.finlegend .gpm::before { color:#A9B3BD; }
.finlegend .yoy::before { color:#5B9BD5; }
.finlegend .src { margin-left:auto; font-size:14px; font-weight:400; color:var(--mute); }
.finlegend .seglg { cursor:pointer; user-select:none; }
.pxret { font-size:15px; font-weight:800; margin-left:8px; }
.pxbtns { margin-left:auto; display:inline-flex; gap:4px; float:right; }
.pxb { background:#17202a; color:#9fb0c0; border:1px solid #2a3642; border-radius:6px; padding:3px 10px; font-size:13px; font-weight:700; cursor:pointer; }
.pxb.pxlog { margin-left:8px; }
.pxb.on { background:#22374d; color:#e6edf3; border-color:#5B9BD5; }
.pxsvg { touch-action:none; cursor:crosshair; user-select:none; }
.finlegend .seglg.off { opacity:.35; text-decoration:line-through; }
.epsrow { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px; }
.epsbox { background:#141c24; border:1px solid var(--line); border-radius:7px;
          padding:7px 11px; font-size:15px; }
.epsbox b { display:block; color:var(--mute); font-size:13px; font-weight:600; }
.epsbox i { color:var(--mute); font-style:normal; }
.epsbox em { font-style:normal; margin-left:5px; font-weight:700; }
.epsbox em.up { color:var(--ok); }
.epsbox em.dn { color:var(--a1); }
.epsbox.next { border-style:dashed; color:var(--mute); }
/* 표의 시장 칸 — 왼쪽 띠로 캘린더 칩과 같은 색을 쓴다 */
.mcell { white-space:nowrap; box-shadow:inset 3px 0 0 0 var(--mk,transparent); }

/* ── 주목종목 그룹 ─────────────────────────────────────────── */
.groups { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));
          gap:16px; margin-top:14px; }
.gbox { background:var(--panel); border:1px solid var(--line); border-radius:10px;
        padding:12px 14px 10px; min-width:0;
        border-top:3px solid var(--mk,var(--line)); }
/* 전체 보기에서 시장별 묶음 머리 */
.gmkt { font-size:22px; font-weight:800; margin:26px 0 2px;
        padding-left:12px; border-left:5px solid var(--mk,var(--a2)); }
.gbox h3 { font-size:20px; margin:2px 0 10px; font-weight:700; }
.gbox h3 .gn { color:var(--mute); font-size:17px; font-weight:400; margin-left:8px; }
.grow { display:flex; align-items:center; gap:9px; padding:6px 2px;
        border-bottom:1px solid #1a222a; font-size:18px; cursor:pointer; }
.grow:hover { background:#141b22; }
.grow:last-child { border-bottom:0; }
.grow .gc { color:#8fb8dc; font-weight:700; font-size:16px; flex:0 0 46px; }
.grow .gk { flex:1 1 auto; min-width:0; overflow:hidden; text-overflow:ellipsis;
            white-space:nowrap; }
.grow .ge { color:var(--mute); font-size:15px; }
.grow .gd { flex:0 0 auto; color:var(--a3); font-size:17px; font-weight:700; }
.grow .gd.past { color:var(--mute); font-weight:400; }

/* ── 발표 건수 차트 ────────────────────────────────────────── */
.chartbox { background:var(--panel); border:1px solid var(--line); border-radius:10px;
            padding:14px 12px 8px; margin-top:14px; overflow-x:auto; }
/* ── 상세 모달 ─────────────────────────────────────────────── */
.mdback { position:fixed; inset:0; background:rgba(6,10,14,.82); z-index:50;
          display:flex; align-items:center; justify-content:center; padding:24px; }
.mdback[hidden] { display:none; }
.md { background:var(--panel); border:1px solid var(--line); border-radius:12px;
      max-width:1000px; width:100%; padding:22px 24px;
      max-height:88vh; overflow-y:auto; }
.md .mt { font-size:26px; font-weight:800; margin:0 0 4px; }
.md .ms { color:var(--mute); font-size:18px; margin:0 0 14px; }
.md dl { display:grid; grid-template-columns:auto 1fr; gap:8px 16px; margin:0 0 18px;
         font-size:19px; }
.md dt { color:var(--mute); }
.md dd { margin:0; }
.md .mact { margin-top:18px; padding-top:14px; border-top:1px solid var(--line); display:flex; gap:10px; flex-wrap:wrap; }

/* ── 폰 모드(body.ph, 회원님 11/28 docs/intent/phone-search.md) ─────────────
   화면은 폰에서도 1440 으로 그린다(위 '폰에서도 PC 화면 그대로'). 그 위에 돋보기·검색·상세창만
   폰 크기로 띄운다 — zoom 으로 키워 '보이는 화면'(visualViewport) 한 장에 맞춘다. 값은 phFit() 이 잰다.
   **transform:scale 은 쓰지 말 것** — 사파리는 작게 그린 그림을 늘려 붙여 흐려진다(11/29 회원님 캡처).
   zoom 만 쓰면 사파리의 글자 자동 키우기(text-size-adjust)가 덩어리마다 제멋대로 키워 깨알·큰 글씨가 섞였다(11/29) —
   폰 층이 열려 있는 동안 html 에 phopen 을 달아 화면 전체의 자동 키우기를 끈다(층 안만 끄면 사파리가 안 듣는다).
   --phz 배율 · --phx/--phy/--phvw/--phvh 보이는 화면의 자리(CSS px) · --phw/--phh 폰 크기 안쪽 폭·높이 */
.phlayer { display:none; }
html.phopen, html.phopen body, body.ph .phlayer, body.ph .mdback { -webkit-text-size-adjust:100%; text-size-adjust:100%; }
body.ph .phlayer { display:flex; position:fixed; inset:auto; left:var(--phx); top:var(--phy);
  width:var(--phvw); height:var(--phvh); pointer-events:none; z-index:45;
  align-items:flex-start; justify-content:flex-start; }
body.ph .phlayer.phfabl { align-items:flex-end; justify-content:flex-end; }
body.ph .phlayer > * { pointer-events:auto; flex:none; zoom:var(--phz); }
body.ph .phlayer.phfabl > * { margin:0 18px 22px 0; }
.phfab { width:60px; height:60px; border-radius:50%; border:1px solid var(--line);
  background:var(--panel); color:var(--fg); font-size:28px; box-shadow:0 4px 16px rgba(0,0,0,.5); cursor:pointer; }
body.ph .phlayer.phfind { z-index:55; }
body.ph .phlayer.phfind[hidden], .phlayer[hidden] { display:none; }
.phpanel { width:var(--phw); height:var(--phh); background:var(--bg); display:flex; flex-direction:column;
  box-sizing:border-box; padding:14px 14px 0; }
.phbar { display:flex; gap:8px; align-items:center; }
.phbar input { flex:1; min-width:0; font-size:18px; padding:12px 14px; border-radius:10px;
  border:1px solid var(--line); background:var(--panel); color:var(--fg); }
.phbar button, .phx { font-size:16px; padding:10px 14px; border-radius:10px; border:1px solid var(--line);
  background:var(--panel); color:var(--fg); }
.phres { flex:1; overflow-y:auto; margin-top:10px; -webkit-overflow-scrolling:touch; }
.phres .fqi { display:flex; flex-wrap:wrap; gap:4px 8px; align-items:baseline; padding:14px 6px;
  border-bottom:1px solid var(--line); font-size:17px; }
.phres .fqc, .phres .fqd { font-size:14px; color:var(--mute); }
.phres .fqnone { padding:18px 6px; color:var(--mute); font-size:15px; }
.phx { display:none; }
body.ph .mdback { inset:auto; left:var(--phx); top:var(--phy); width:var(--phvw); height:var(--phvh);
  padding:0; align-items:flex-start; justify-content:flex-start; }
body.ph .md { zoom:var(--phz); flex:none; width:var(--phw); height:var(--phh);
  max-width:none; max-height:none; border-radius:0; border:0; padding:12px 14px 40px; box-sizing:border-box;
  -webkit-overflow-scrolling:touch; }
body.ph .md .phx { display:block; position:sticky; top:0; float:right; z-index:2; margin:0 0 6px 8px; }
body.ph .md .mt { font-size:22px; }
/* 그래프·표는 폰 폭에 딱 맞춰 한눈에(텔레그램 그림처럼) — 옆으로 밀지 않는다(회원님 11/28 "한눈에 보고 싶다"). */
body.ph .md #mdFin svg { min-width:0 !important; max-width:100% !important; width:100% !important; height:auto; }
body.ph .md .finbox, body.ph .md .chartbox { overflow:visible; }
/* 그래프 안 글씨는 phFitWide 가 1.5배로 키운다(글자마다 크기가 박혀 있어 CSS 로는 안 덮인다). */
body.ph .md .ms { font-size:15px; }

/* ── 방금 발표(오른쪽 위 피드) ─────────────────────────────────
   실제 공시 시각이 있는 줄(시각정확도 1: 미국 8-K 접수 · 일본 TDnet · 홍콩
   HKEXnews)만 싣는다 — 「경」으로 어림한 시각을 '방금'이라 부르면 거짓말이다.
   나라는 칩과 같은 규칙(--mk 왼쪽 띠·국기)으로 가른다. */
.foot { color:var(--mute); font-size:17px; margin-top:56px; line-height:1.7;
        border-top:1px solid var(--line); padding-top:18px; }
.foot a { color:var(--a2); }
.samurai-nav { display:flex; flex-wrap:wrap; }
.samurai-nav a { text-decoration:none; }
.samurai-nav a:hover, .samurai-nav a:focus-visible { color:var(--fg); background:var(--panel); }
/* ══ 단말기 마감(회원님 12/23) — 까닭은 docs/notes/screen.md 「단말기 마감」 ══
   각진 표 한 장, 강조는 금색(--a3), 글꼴은 전부 42dot Sans. 차트는 건드리지 않는다. */
:root { --ln:#2d3a45; --sub:#c3ced7; }
.btn, select, .mnbar select, input[type=search], .tools, .cmpb, .cmpcard, .cmpchip, .cmpx, .fqlist,
.weeknav, .day, .chip, .fdnew, .more, .mpick .mp, .cal .fl, .feed .fl, .weeknav .fl { border-radius:0; }
input[type=search] { background:#0a0e12; border-color:var(--ln); }
input[type=search]:focus { outline:1px solid var(--a3); border-color:var(--a3); }
select { appearance:none; -webkit-appearance:none; border-color:var(--ln); padding-right:34px !important; background-color:#0a0e12;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10' fill='none'%3E%3Cpath d='M1 3h8L5 8z' fill='%23FFB020'/%3E%3C/svg%3E") !important; background-position:right 13px center !important; background-size:9px !important; background-repeat:no-repeat !important; }
.chk input { appearance:none; -webkit-appearance:none; flex:none; width:16px; height:16px; margin:0;
  border:1.5px solid #6b7d8b; background:none; }
.chk input:checked { border-color:var(--a3); background:var(--a3) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='none'%3E%3Cpath d='M3 8.2l3.4 3.4L13 4.6' stroke='%230f1419' stroke-width='2.2'/%3E%3C/svg%3E") center/100% no-repeat; }
.chk input:focus-visible { outline:2px solid #fff; outline-offset:1px; }
.btn:hover { border-color:var(--a3); color:var(--a3); }
.tools { background:none; border-color:var(--ln); }
.cmpb { background:none; border-color:var(--ln); font-family:inherit; }
.cmpb:hover, .cmpx:hover, .cmpchip:hover { border-color:var(--a3); }
.cmpb.on { background:var(--a3); border-color:var(--a3); color:#0f1419; }
.find .mag { width:18px; height:18px; background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 18 18' fill='none'%3E%3Ccircle cx='7.5' cy='7.5' r='5.5' stroke='%23FFB020' stroke-width='1.7'/%3E%3Cpath d='M11.6 11.6L17 17' stroke='%23FFB020' stroke-width='1.7'/%3E%3C/svg%3E") center/100% no-repeat; }
/* 맨 위(회원님 12/24 시안 「가2」) — 로고 + 큰 검색칸 한 줄은 내려도 따라온다("회사 검색을 엄청 자주 쓰고 저게 생명"). 메뉴는 그 아랫줄. */
html { scroll-padding-top:112px; }
body { padding-top:0; }
.topbar { position:sticky; top:0; z-index:44; margin:0 -28px; padding:0 28px; background:var(--bg); border-bottom:1px solid var(--ln); }
body.ph .topbar { position:relative; }
.topbar .in { max-width:1680px; margin:0 auto; height:92px; display:flex; align-items:center; gap:44px; }
.topbar h1 { font-size:27px; letter-spacing:-.02em; margin:0; gap:7px; flex-wrap:nowrap; white-space:nowrap; }
.topbar h1 .mark { margin-right:5px; }
.topbar h1 .byline { font-size:16px; font-weight:500; }
.topbar .find { flex:1; max-width:none; margin:0; }
.topbar .find input[type=search] { width:100%; height:60px; box-sizing:border-box; padding:0 22px 0 62px; font-size:22px; font-weight:600;
  color:#fff; border:2px solid var(--a3); }
.topbar .find input::placeholder { color:var(--mute); font-weight:500; }
.topbar .find .mag { left:22px; width:25px; height:25px; }
.topbar .fqi { font-size:20px; padding:13px 22px; }
.samurai-nav { gap:0; margin:0 -28px 32px; padding:0 max(28px, calc((100% - 1680px) / 2)); border-bottom:1px solid var(--ln); }
.samurai-nav a { display:flex; align-items:center; height:56px; box-sizing:border-box; padding:0 20px; font-size:18px; font-weight:600; color:var(--sub);
  border:0; white-space:nowrap; }
.samurai-nav a:first-child { margin-left:-20px; }
.samurai-nav a[aria-current="page"] { color:var(--a3); font-weight:800; border:0; box-shadow:inset 0 -4px 0 var(--a3); }
@media (min-width:901px) and (max-width:1500px) { .samurai-nav a { padding:0 13px; } .samurai-nav a:first-child { margin-left:-13px; } }
.lab { font-size:18px; font-weight:700; color:var(--a3); margin:0 0 6px; }
/* 방금 발표 — 가로 다섯 칸. 오른쪽 글을 누르면 72시간치가 다 펼쳐진다. */
.feed { margin:0 0 40px; }
.fdhead { display:flex; align-items:baseline; justify-content:space-between; margin-bottom:11px; font-size:18px; font-weight:700; color:var(--a3); }
.fdmeta { background:none; border:0; padding:4px 0; font:inherit; font-size:16px; font-weight:500; color:var(--mute); cursor:pointer; }
.fdmeta:hover { color:var(--a3); }
.fdmeta.can::after { content:''; display:inline-block; width:7px; height:7px; margin:0 3px 3px 10px; border:solid currentColor; border-width:0 2px 2px 0; transform:rotate(45deg); }
.feed.all .fdmeta.can::after { margin-bottom:-1px; transform:rotate(225deg); }
.fdlist { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; }
.feed:not(.all) .fd:nth-child(n+6) { display:none; }
.feed.all .fdlist { max-height:460px; overflow-y:auto; scrollbar-width:thin; scrollbar-color:#2f4252 transparent; }
.fd { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:7px 10px; align-items:center; padding:15px 18px 14px; background:#18212a; cursor:pointer; }
.fd:hover { background:#1c2731; }
.fd > * { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-size:15.5px; color:var(--sub); }
.fd .fn { font-size:19px; font-weight:700; color:#fff; }
.fd .fn .fl { margin-right:7px; }
.fd .ft { font-size:19px; font-weight:700; text-align:right; color:var(--ok); font-variant-numeric:tabular-nums; }
.fd .fa { text-align:right; }
.fd .fc { color:var(--mk); font-weight:700; }
.fd.new .ft { color:var(--a1); }
.fdnew { font-size:12px; font-weight:800; color:#fff; background:var(--a1); padding:1px 6px; margin-right:6px; }
.fdnone { grid-column:1 / -1; color:var(--mute); font-size:15px; padding:8px 0; }
/* 주 이동 줄 — 왼쪽에 큰 날짜(누르면 주 고르기), 오른쪽에 나라·시총. 표와 떨어져 있다. */
.weeknav { gap:10px; padding:0; margin:14px 0 16px; border:0; background:none; }
.weeknav .wtitle { position:relative; display:flex; align-items:center; gap:14px; height:48px; margin-right:10px; white-space:nowrap; }
.weeknav .wlabel { font-size:34px; font-weight:800; letter-spacing:-.02em; color:#fff; line-height:1; }
.weeknav .wlabel::after { content:''; display:inline-block; vertical-align:5px; margin-left:12px;
  border:7px solid transparent; border-top:9px solid var(--a3); border-bottom:0; }
.weeknav .wtitle:hover .wlabel { color:var(--a3); }
.weeknav .wtitle:focus-within { outline:2px solid var(--a3); outline-offset:3px; }
.weeknav .wsum { font-size:19px; font-weight:600; color:var(--a3); }
/* 고르는 칸은 투명하게 날짜 위에 덮는다 — 날짜를 두 번 쓰지 않으려고. */
#wPick { position:absolute; inset:0; width:100%; height:100%; max-width:none; opacity:0; cursor:pointer; font-size:17px; }
/* 단추는 날짜 앞에 둔다 — 뒤에 두면 「12/28 ~ 1/1 (2027)」처럼 날짜 길이가 달라질 때마다 단추가 옮겨가 연달아 못 누른다(회원님 12/25) */
.weeknav .wmove { display:flex; order:-1; margin-right:10px; touch-action:manipulation; user-select:none; -webkit-user-select:none; }
.weeknav .btn { display:flex; align-items:center; justify-content:center; height:48px; padding:0 18px; margin:0;
  background:none; border:1px solid #3a4a57; font-size:18px; font-weight:700; white-space:nowrap; }
.weeknav .btn + .btn { border-left:0; }
.weeknav .btn.ar { width:50px; padding:0; }
.weeknav .btn.ar::before { content:''; width:11px; height:11px; border:solid currentColor; border-width:0 0 2.5px 2.5px;
  transform:translateX(3px) rotate(45deg); }
.weeknav #wNext::before { transform:translateX(-3px) rotate(225deg); }
.weeknav .btn:hover:not(:disabled) { background:var(--a3); color:#0f1419; }
.weeknav .mpick { gap:0; flex-wrap:nowrap; border:1px solid #3a4a57; }
.weeknav .mpick:empty { display:none; }
.mpick .mp { height:46px; padding:0 13px; background:none; border:0; border-right:1px solid var(--ln);
  font-size:18px; font-weight:700; color:#8296a5; white-space:nowrap; }
.mpick .mp:last-child { border-right:0; }
.mpick .mp .fl { font-size:19px; margin-right:3px; }
.mpick .mp:not(.on) .fl { opacity:.35; }
.mpick .mp.on { background:#22303c; border-color:var(--ln); color:#fff; }
.weeknav select { font-size:17px; font-weight:600; letter-spacing:-.02em; }
.weeknav #fCap { height:48px; background-color:transparent; border:1px solid #3a4a57; padding:0 34px 0 16px; }
.weeknav select option { background:#0f1419; }
/* 주간 표 */
.cal { gap:0; align-items:stretch; border:1px solid var(--ln); }
.day, .day.today { background:none; border:0; border-right:1px solid var(--ln); box-shadow:none; }
.day:last-child { border-right:0; }
.day.today { background:#141b22; }
.dh { height:46px; padding:0 12px; gap:9px; align-items:center; background:#18212a; border-color:var(--ln); }
.dh .dnum { order:-1; font-size:25px; font-weight:600; }
.dh .dow { font-size:17px; color:var(--sub); }
.dh .dcnt { font-size:16px; color:var(--sub); }
.dh .dcnt b { font-size:19px; font-weight:600; }
.dh .todaytag { background:none; padding:0; margin:0; font-size:16px; }
.day.today .dh { background:var(--a3); border-color:var(--a3); }
.day.today .dh .dnum, .day.today .dh .dow, .day.today .dh .dcnt, .day.today .dh .dcnt b, .day.today .dh .todaytag { color:#0f1419; }
.dbody { padding:0; }
/* 종목 한 줄 = 국기 · 코드 · 이름 · 시각 · 시총. 시장 하나만 보면 국기가 빠지므로 grid 가 아니라 flex. */
.chip, .chip.done { gap:5px; height:42px; margin:0; padding:0 9px; background:none; border:0; border-bottom:1px solid #212c35;
  box-shadow:none; font-size:16px; font-weight:600; letter-spacing:-.02em; }
.chip:hover { background:#1c2731; }
.chip .fl { font-size:12px; margin-right:1px; }
.chip .cd { font-size:14px; font-weight:600; letter-spacing:-.03em; min-width:42px; }
.chip .we { order:1; border:0; padding:0; font-weight:600; color:var(--a3); }
.chip .cn { order:0; line-height:1.3; position:relative; top:1px; }
.chip .tm { order:2; font-size:14px; font-weight:500; letter-spacing:-.03em; font-variant-numeric:tabular-nums; padding:0; border:0; background:none; color:var(--sub); opacity:1; }
.chip .tm.ok { color:var(--ok); font-weight:600; }
.chip .cc { order:3; min-width:32px; text-align:right; font-size:14px; font-weight:500; letter-spacing:-.03em; font-variant-numeric:tabular-nums; color:var(--sub); }
.dsec.gap { margin:0; padding:10px 12px; border:0; color:var(--mute); font-size:15px; font-weight:500; word-break:keep-all; }
.dsec.gap:not(:last-child) { border-bottom:1px solid #212c35; }
.more { height:42px; margin:0; padding:0; border:0; color:var(--a3); font-weight:600; }
.more:hover { background:#1c2731; }
@media (max-width:1400px) { .day { border-bottom:1px solid var(--ln); } }
/* 넓은 화면(1600 이상)에서는 날짜와 종목 줄을 한 단계 크게. 좁은 화면은 이름이 잘려서 그대로 둔다. */
.weeknav .wtitle { height:56px; }
.weeknav { margin:0 0 18px; align-items:flex-end; }
.weeknav .wlabel { font-size:44px; letter-spacing:-.035em; }
.weeknav .wsum { font-size:21px; font-weight:700; }
.mpick .mp .n { display:none; }
.dh { height:56px; }
.dh .dnum { font-size:31px; font-weight:800; }
.dh .dow, .dh .todaytag { font-size:18px; font-weight:700; }
.dh .dcnt b { font-size:21px; }
@media (min-width:1600px) {
  .weeknav .wtitle { height:62px; margin-right:20px; }
  .weeknav .wlabel { font-size:54px; }
  .weeknav .wlabel::after { border-width:10px 9px 0; margin-left:16px; vertical-align:10px; }
  .weeknav .wsum { font-size:24px; }
  .mpick .mp .n { display:inline; margin-left:7px; font-weight:500; color:var(--mute); }
  .dh { height:62px; padding:0 16px; }
  .dh .dnum { font-size:34px; }
  .chip, .chip.done { height:50px; padding:0 14px; font-size:17.5px; font-weight:700; }
  .chip .cd, .chip .tm, .chip .cc { font-size:15.5px; }
  .chip .fl { font-size:16px; }
  .dsec.gap { padding-left:16px; font-size:15.5px; }
}
/* 상세창 — 둥근 모서리만 각지게, 색·배치는 그대로(회원님 12/23 "지금이 좋은거같아 … 둥근부분들 네모낳게"). 국기(.fl)와 차트 그림은 제외 */
.md,.md :not(svg):not(svg *):not(.fl),.hdtip { border-radius:0 !important; }
/* 상세창 바탕을 첫 화면(#0f1419)과 같게 — 12/23 회원님. 안쪽 칸도 한 단계씩 같이 내린다. */
.md { --panel:#0f1419; border-color:var(--ln); }
.md .biz, .md .brief { background:#141b22; }
.md .fctab tbody tr { background:#0f1419 !important; }
.md .hdtab tbody td { background:#0f1419; }
.md .fctab tbody th, .md .hdtab tbody th { background:#141c24 !important; }
.md .fctab thead th, .md .hdtab thead th { background:#182a3c !important; }
.md .fctab thead th.cur { background:#214766 !important; }
.md .hdtab tr.hdf > * { background:#1f1e16 !important; }
button, select, input { font-family:inherit; }   /* 폰 「닫기」·주가 기간 버튼이 Arial 로 떴다 */
.pxb { font-family:inherit; }
/* 상세창 「다」(12/24 회원님: "다 로 하되 순서는 지금처럼 시총 PER 주주구성 먼저") — 창 폭 1000 은 그대로 둔다(넓히면 텔레그램으로 보낼 때 글씨가 작아진다).
   이름·탭·단추를 위에 붙는 한 줄(.mdhd)로 모으고, 발표 시각·업종·시장은 칸 한 줄로. 안쪽 순서는 finBlock 그대로. */
.mdback { padding:28px 24px; }
.md { padding:0 32px 26px; max-height:calc(100vh - 56px); scroll-padding-top:96px; }
.mdhd { position:sticky; top:0; z-index:30; display:flex; align-items:center; gap:14px; min-height:78px; margin:0 -32px 20px; padding:0 32px;
  background:#141b22; border-bottom:1px solid var(--ln); }
.md .mdhd .mt { display:flex; align-items:center; gap:14px; margin:0; min-width:0; font-size:32px; font-weight:800; letter-spacing:-.03em; line-height:1.15; color:#fff; }
.mdhd .mt .fl { flex:none; font-size:28px; }
.mdhd .mt .cd { font-size:22px; font-weight:700; letter-spacing:0; color:var(--mk); white-space:nowrap; }
.md .mdhd .ms { flex:1 1 0; min-width:0; margin:0; font-size:16px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.mdhd .mdtabs { margin:0; border:0; align-self:stretch; flex:none; }
.mdhd .mdtabs button { margin:0; padding:0 20px; font-size:20px; font-weight:600; color:var(--sub); border:0; }
.mdhd .mdtabs button.on { color:var(--a3); font-weight:800; box-shadow:inset 0 -4px 0 var(--a3); }
.mdhd .phx { display:block; flex:none; float:none; position:static; margin:0; height:46px; padding:0 16px; border:1px solid #3a4a57; background:none; color:var(--fg);
  font-size:16.5px; font-weight:700; white-space:nowrap; cursor:pointer; }
.mdhd .phx:hover { background:#22303c; }
.md dl { display:flex; gap:0; margin:0 0 20px; border:1px solid var(--ln); }
.md dl[hidden] { display:none; }
.md dl > div { flex:1 1 auto; padding:11px 16px 12px; border-right:1px solid var(--ln); }
.md dl > div:last-child { border-right:0; }
.md dt { font-size:15px; margin-bottom:2px; }
.md dd { font-size:18px; font-weight:700; }
.md .biz { background:none; border:0; padding:0; margin:0 0 20px; font-size:20px; font-weight:600; }
#mdFin, #mdCC { margin-top:0; }
/* 회사 소개(회원님 12/24 시안 「나」, "글씨체는 저거보단 좀 작게.. 너무 부담스럽게 큼") — 노란 띠 상자, 왼쪽 하는 일 · 오른쪽 업종·시장 */
.md #mdList { display:block; border:0; margin:0 0 20px; }
.md #mdList[hidden] { display:none; }
#mdFin > .biz { display:none; }
.md #mdList .cohd { display:flex; align-items:stretch; padding:0; border:0; background:#18212a; border-left:5px solid var(--a3); }
.md #mdList .cohd .cob { order:1; flex:1 1 0; min-width:0; padding:13px 18px 14px; border:0; align-self:center; }
.md #mdList .cohd .cot { order:2; flex:0 0 auto; min-width:160px; max-width:290px; box-sizing:border-box; display:flex; flex-direction:column; align-items:flex-start; justify-content:center; gap:4px; padding:11px 16px 12px; border:0; border-left:1px solid #33414d; }
.cohd p { margin:0; word-break:keep-all; overflow-wrap:anywhere; text-wrap:balance; }
.cohd .co1 { color:#fff; font-size:24px; font-weight:700; line-height:1.36; letter-spacing:-.02em; }
.cohd .co1.s2 { font-size:21px; } .cohd .co1.s3 { font-size:19px; } .cohd .co1.raw { font-size:17px; font-weight:600; letter-spacing:0; line-height:1.45; text-wrap:wrap; }
.cohd .co2 { color:#fff; font-size:17px; font-weight:500; line-height:1.45; }
.cohd .co1 + .co2 { margin-top:4px; }
.cohd .cos, .cohd .com, .cohd .cor { color:#fff; font-size:16px; font-weight:600; line-height:1.3; word-break:keep-all; }
.cohd .cos { color:var(--a3); font-size:18px; font-weight:700; }
.cohd .cor { font-size:15px; } .cohd .cor b { margin-left:6px; font-weight:700; } .cohd .cor .dim { display:none; }
body.ph .md { padding:0 14px 40px; scroll-padding-top:120px; }
body.ph .mdhd { flex-wrap:wrap; gap:0 10px; margin:0 -14px 14px; padding:10px 14px 0; min-height:0; }
body.ph .md .mdhd .mt { flex:1 1 calc(100% - 90px); width:0; font-size:22px; gap:9px; min-height:42px; }
body.ph .mdhd .mt > span:nth-child(2) { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
body.ph .mdhd .mt .fl { font-size:20px; }
body.ph .mdhd .mt .cd { font-size:16px; }
body.ph .md .mdhd .ms { display:none; }
body.ph .md .mdhd .phx { display:block; position:static; float:none; order:1; margin:0; flex:none; height:40px; font-size:15px; padding:0 13px; }
body.ph .mdhd .mdtabs { order:3; height:46px; }
body.ph .mdhd .mdtabs button { font-size:18px; padding:0 16px; }
body.ph .md dl { flex-wrap:wrap; }
body.ph .md dl > div { padding:9px 11px; }
/* 폰 컨콜 톤 표 — 칸이 좁아 「자신 있음」이 잘렸다 */
body.ph .cctone { width:100% !important; table-layout:fixed; }
body.ph .cctone th, body.ph .cctone td, body.ph .cctone th *, body.ph .cctone td * { font-size:12.5px !important; letter-spacing:-.04em; }
body.ph .cctone th, body.ph .cctone td { padding-left:3px !important; padding-right:3px !important; }
body.ph .cctone thead th .now { display:none; }
body.ph .md #mdList { margin-bottom:14px; }
body.ph .md #mdList .cohd { flex-direction:column; }
body.ph .md #mdList .cohd .cob { flex:none; align-self:stretch; padding:10px 12px 11px; }
body.ph .md #mdList .cohd .cot { flex:none; min-width:0; max-width:none; flex-direction:row; flex-wrap:wrap; align-items:center; justify-content:flex-start; gap:3px 11px; padding:7px 12px 8px; border-left:0; border-top:1px solid #33414d; }
body.ph .cohd .co1 { font-size:19px; } body.ph .cohd .co1.s2 { font-size:17.5px; } body.ph .cohd .co1.s3 { font-size:16.5px; } body.ph .cohd .co1.raw { font-size:15px; }
body.ph .cohd .co2 { font-size:15px; }
body.ph .cohd .cos { font-size:15.5px; } body.ph .cohd .com, body.ph .cohd .cor { font-size:14px; }
body.ph .md dt { font-size:13px; } body.ph .md dd { font-size:15px; }
/* 아래쪽 구역까지 같은 각진 표로(회원님 12/23) */
/* 표·상자 공통 */
.mnboard,.mnnews,.mncompany .mnticker,.mnnews .mnnewsmore,.mnbar select,.board .bdc,.board .bdl,.board .bds,.board .ld .lw,.board .bar i,.scroll,.qtag,.gbox,.chartbox,.mcard,.mnrows { border-radius:0; }
/* 3 일본 월매출 */
.mnbar { border-color:var(--ln); gap:0; }
.mnbar button { padding:12px 16px; color:var(--mute); }
.mnbar button[aria-selected="true"] { color:#FFCB05; border-bottom:3px solid #FFCB05; }
.mnbar select { background-color:#0a0e12; border-color:var(--ln); color:var(--fg); padding:8px 12px; font-size:17px; }
.mnsummary,.mnfoot { color:var(--sub); }
.mnscrollhint { display:none; }
.mnnews { background:none; border:1px solid var(--ln); padding:10px 14px; font-size:14px; color:var(--sub); }
.mnnews > b { color:var(--a3); }
.mnnews button { color:var(--fg); }
.mnnews .mnnewsd { color:var(--mute); }
.mnnews .mnnewsmore { border:0; color:var(--a3); font-weight:600; }





.mnboard { background:none; border-color:var(--ln); scrollbar-color:#3a4a57 transparent; }
.mnmatrix th,.mnmatrix td { border-right:1px solid #212c35; border-bottom:1px solid #212c35; height:62px; }
.mnmatrix thead th,.mnmatrix thead th:first-child,.mnmatrix thead .mncaphead,.mnmatrix thead .mncoverhead { background:#18212a; color:var(--sub); font-weight:600; border-right:1px solid var(--ln); border-bottom:1px solid var(--ln); height:64px; line-height:1.5; }
.mnmatrix .mnsort { min-height:64px; }
.mnmatrix th:first-child,.mnmatrix .mncapcell,.mnmatrix .mncoverage { background:var(--bg); border-right:1px solid var(--ln); color:var(--fg); }
.mnmatrix .mncompany { padding:9px 14px; font-size:17px; font-weight:700; }
.mncompany small { margin-top:3px; gap:8px; color:var(--mute); font-size:13px; }
.mncompany .mnticker { background:none; border:0; padding:0; color:var(--a1); font-size:14px; font-weight:600; letter-spacing:0; }
.mncoverage strong { color:var(--fg); font-weight:600; }
.mncoverage small { color:var(--mute); margin-top:1px; }
.mnmatrix .mncapcell { font-size:16px; font-weight:600; }
.mnmatrix .mncell { min-height:62px; }
.mnmatrix .mnyear { border-left:1px solid #4a5a67; }

.mnmatrix thead .mnlatestcol { background:var(--a3) !important; color:#0f1419; font-weight:700; }
.mnaudit th,.mnaudit td { border-color:#212c35; color:var(--sub); }
.mnaudit button { color:var(--fg); }
/* 해외 월매출 — 같은 표에 지역 칸과 국내 칸을 더한 것. 지역·해외·국내 칸은 옆으로 밀어도 붙어 있다. */
.mnboard { --mn-area:150px; }
.mnmatrix.mnovt { min-width:0; }
.mnmatrix.mnovt tbody tr { cursor:pointer; }
.mnmatrix.mnovt td { font-weight:700; }
.mnmatrix.mnovt td.mnovarea { text-align:left; padding:0 14px; font-size:17px; font-weight:700; }
.mnovarea small { display:block; margin-top:2px; font-size:14px; font-weight:500; color:var(--mute); }
.mnmatrix.mnovt .mnlatestcol { right:92px; font-size:18px; }
.mnmatrix.mnovt .mnovhome { position:sticky; right:0; z-index:2; border-left:1px solid var(--ln); }
.mnmatrix.mnovt thead .mnovhome { z-index:4; color:#fff; }

.mnovs { overflow-x:auto; }
.mnovs table { width:100%; border-collapse:collapse; font-size:17px; font-variant-numeric:tabular-nums; }
.mnovs th,.mnovs td { height:46px; padding:0 6px; border:1px solid #212c35; text-align:center; font-weight:700; white-space:nowrap; }
.mnovs thead th { background:#18212a; color:var(--sub); font-weight:600; font-size:16px; }
.mnovs thead small { display:block; font-size:13px; color:var(--mute); font-weight:500; }
.mnovs tbody th { text-align:left; padding:0 12px; color:#fff; }
.mnovs tbody td.b { text-align:left; padding:0 12px; color:var(--sub); font-weight:500; font-size:15px; }
.mnovs tr.home + tr.ov > * { border-top:2px solid #4a5a67; }
.mnovs td.last { font-size:18px; font-weight:800; }
.mnovc { margin:18px 0 0; font-size:20px; font-weight:800; color:#fff; }
.mnmatrix.mnovt thead th:first-child,.mnmatrix.mnovt thead .mncaphead { text-align:left; padding:0 14px !important; }
.mnovs table { table-layout:fixed; }
.mnovs th:first-child { width:152px; } .mnovs th:nth-child(2) { width:92px; text-align:left; padding:0 12px; } .mnovs thead th:first-child { text-align:left; padding:0 12px; }
.mnovd .mpdf { color:var(--a3); text-decoration:none; }
@media(max-width:700px) {
  .mnboard { --mn-area:86px; }
  .mnmatrix.mnovt { min-width:1000px; }
  .mnmatrix.mnovt td.mnovarea { padding:0 6px; font-size:13px; }
  .mnovarea small { font-size:11px; }
  .mnmatrix.mnovt .mnlatestcol,.mnmatrix.mnovt tbody .mnovhome { position:static; }
  .mnmatrix.mnovt thead .mnlatestcol,.mnmatrix.mnovt thead .mnovhome { position:sticky; right:auto; }
  .mnovs table { min-width:760px; }
}
/* 월매출 「카드 + 표」(12/24 회원님: "가독성 슈퍼개선 · 시각화") — 위 「잘 나가는 회사」 카드, 아래 24개월 표. */
.mvh { display:flex; align-items:baseline; gap:14px; margin:26px 0 16px; }
.mvh > b { font-size:38px; font-weight:800; letter-spacing:-.03em; color:#fff; line-height:1.2; }
.mvh > span { font-size:19px; color:var(--mute); }
.mvt { display:flex; margin-left:auto; border:1px solid #3a4a57; align-self:center; }
.mvt button { height:46px; padding:0 18px; border:0; border-right:1px solid var(--ln); background:none; color:#8296a5; font:inherit; font-size:17px; font-weight:700; cursor:pointer; }
.mvt button:last-child { border-right:0; }
.mvt button:hover { color:#fff; }
.mvt button.on { background:#22303c; color:#fff; }
.mvc { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; }
.mvk { display:block; width:100%; min-width:0; background:#18212a; border:0; padding:18px 20px 12px; text-align:left; font:inherit; color:var(--fg); cursor:pointer; }
.mvk:hover { background:#1e2933; }
.mvk .t { display:flex; align-items:flex-start; gap:10px; }
.mvk .t > span:first-child { min-width:0; }
.mvk .n { display:block; font-size:22px; font-weight:700; color:#fff; line-height:1.2; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.mvk .c { display:block; font-size:16px; color:var(--sub); margin-top:5px; white-space:nowrap; }
.mvk .c em { font-style:normal; font-weight:700; color:var(--a1); }
.mvk .v { margin-left:auto; font-size:40px; font-weight:800; letter-spacing:-.03em; line-height:1; color:var(--a1); white-space:nowrap; }
.mvk .v.dn { color:var(--ok); }
.mvk svg { display:block; width:100%; height:auto; margin-top:14px; }
.mvk svg text { font-family:inherit; font-variant-numeric:tabular-nums; }
.mvmore { display:block; width:100%; height:54px; margin-top:14px; border:1px solid #3a4a57; background:none; color:var(--fg); font:inherit; font-size:18px; font-weight:700; cursor:pointer; }
.mvmore:hover { background:#18212a; }
/* 5년 흐름 카드 + 업계 온도(12/25 회원님: 시안 5번을 5년치로, 11번도 흥미롭다) */
.mvk.y5 { padding:16px 18px 10px; }
.mvk.y5 .v { font-size:34px; }
.mvk.y5 svg { margin-top:10px; }
.mvk.y5.ov .c b { color:var(--hi,#FFB020); font-weight:700; }
.mvk.y5 .h { display:block; font-size:16px; font-weight:600; color:var(--sub); margin-top:4px; }
.mvk.y5 .h b { color:var(--a1); font-weight:800; }
.mvk.y5 .h b.dn { color:var(--ok); }
.mvk.y5.mnflash { animation:mnflash 2.6s ease-out; }
.mvt + .mvt { margin-left:10px; }
.mvg { display:flex; flex-wrap:wrap; gap:6px 26px; margin:0 0 12px; font-size:18px; font-weight:700; }
.mvg i { display:inline-block; width:26px; height:5px; margin-right:9px; vertical-align:middle; }
.mvg i.dot { width:11px; height:11px; border-radius:50%; }
.mvs { font-size:24px; font-weight:800; color:#fff; margin:22px 0 10px; }
.mvs small { font-size:17px; font-weight:600; color:var(--sub); }
.mvk.bz { cursor:default; }
.mvk.bz:hover { background:#18212a; }
.mvtemp svg { display:block; user-select:none; -webkit-user-select:none; width:100%; height:auto; }
.mvtemp svg text { font-family:inherit; font-variant-numeric:tabular-nums; }
#mnTip { position:fixed; z-index:60; display:none; pointer-events:none; padding:9px 13px; background:#0b1015; border:1px solid #4a5a67; color:#fff; font-size:17px; font-weight:700; line-height:1.55; white-space:nowrap; }
#mnTip span { color:var(--sub); font-weight:600; margin-right:9px; }
.bzl { display:flex; flex-wrap:wrap; gap:6px 24px; margin:0 0 8px; font-size:18px; font-weight:700; color:#fff; }
.bzl i { display:inline-block; width:14px; height:14px; margin-right:8px; vertical-align:-1px; }
#mnTip .bzt { min-width:220px; font-size:16px; line-height:1.5; }
#mnTip .bzt > b { font-size:19px; font-weight:800; }
#mnTip .bzt .m { color:#c9d4dc; font-weight:600; }
#mnTip .bzt .m b { color:#fff; }
#mnTip .bzt .r { display:flex; justify-content:space-between; gap:22px; }
#mnTip .bzt .r i { font-style:normal; overflow:hidden; text-overflow:ellipsis; max-width:210px; }
#mnTip .bzt .up { color:#F0435A; }
#mnTip .bzt .dn { color:#7FD1A4; }
#mnTip.ph { font-size:42px; padding:20px 28px; border-width:3px; }
#mnTip.ph .bzt { font-size:40px; min-width:560px; }
#mnTip.ph .bzt > b { font-size:48px; }
#mnTip.ph .bzt .r { gap:44px; }
#mnTip.ph .bzt .r i { max-width:460px; }
#mnTop { margin-bottom:34px; }
#mnTop .mnnews { margin:0 0 6px; }
.mnboard { border:0; max-height:900px; }
.mnmatrix .mnrest td { padding:0; border:0; }
.mnmatrix { min-width:1180px; border-collapse:separate; border-spacing:0; }
.mnmatrix th,.mnmatrix td { height:46px; border:0; border-right:1px solid #0f1419; border-bottom:1px solid #0f1419; }
.mnmatrix thead th,.mnmatrix thead th:first-child,.mnmatrix thead .mncaphead { background:#18212a; border:0; height:36px; line-height:1; }
.mnmatrix thead .mny th { height:40px; top:0; }
.mnmatrix thead .mnm th { top:40px; }
.mnmatrix thead .mny .mnyy { font-size:18px; font-weight:700; color:#fff; border-left:2px solid #0f1419; }
.mnmatrix .mnsort { min-height:0; height:100%; padding:0; line-height:1; }
.mnmatrix thead .mnm .mnsort { height:36px; font-size:16px; font-weight:600; color:var(--sub); }
.mnmatrix thead .mny .mnsort { height:76px; font-size:17px; font-weight:700; }
.mnmatrix thead th:first-child .mnsort { text-align:left; padding-left:14px; }
.mnmatrix thead .mncaphead .mnsort { text-align:right; padding-right:14px; font-size:16px; }
.mnmatrix thead .mnsort:hover { color:#fff; background:none; }
.mnmatrix thead th[aria-sort="descending"] .mnsort,.mnmatrix thead th[aria-sort="ascending"] .mnsort { color:var(--a3); box-shadow:inset 0 -3px 0 var(--a3); }
.mnmatrix thead .mnlatestcol .mnsort,.mnmatrix thead .mnlatestcol[aria-sort] .mnsort { color:#0f1419; font-size:19px; font-weight:800; box-shadow:none; }
.mnmatrix th:first-child,.mnmatrix .mncapcell { background:var(--bg); border-right:0; border-bottom:1px solid #212c35; }
.mnmatrix .mncompany { display:flex; align-items:center; height:46px; padding:0 8px 0 14px; font-size:18.5px; font-weight:700; line-height:1; }
.mnmatrix .mncompany i { font-style:normal; flex:0 0 51px; font-size:15px; font-weight:700; color:var(--a1); }
.mnmatrix .mncompany span { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; line-height:1.3; }
.mnmatrix .mncapcell { font-size:16px; font-weight:500; color:var(--sub); text-align:right; padding-right:14px; }
.mnmatrix .mncell { min-height:46px; height:46px; padding:0; font-size:17px; font-weight:700; }
.mnmatrix td.no .mncell { font-size:14px; font-weight:500; }
.mnmatrix tbody .mnlatestcol { background-color:transparent; border-left:3px solid var(--a3); position:static; }
.mnmatrix tbody .mnlatestcol .mncell { font-size:23px; font-weight:800; }
.mnmatrix .mnyear { border-left:3px solid #0f1419; }
.mnmatrix tbody tr:hover th:first-child,.mnmatrix tbody tr:hover .mncapcell { background:#18212a; }
#mnSort[hidden] { display:none; }
.mnmatrix thead .mnm th:first-child { left:auto; z-index:3; padding:0; text-align:center; }
.mnmatrix thead .mnm th:first-child .mnsort { text-align:center; padding:0; }
.mnmatrix thead .mny th:first-child { padding:0; }
.mnmatrix thead .mnlatestcol { border-left:3px solid var(--a3); }
.mvk .v small { font-size:18px; font-weight:700; letter-spacing:0; color:var(--sub); margin-right:8px; }
/* 6 테마별 */
.gmkt { border:0; padding:0; margin:28px 0 0; font-size:20px; }
.groups { gap:0; margin-top:10px; border-top:1px solid var(--ln); border-left:1px solid var(--ln); }
.gbox { background:none; border:0; border-right:1px solid var(--ln); border-bottom:1px solid var(--ln); padding:0; }
.gbox h3 { margin:0; padding:10px 12px; font-size:18px; background:#18212a; border-bottom:1px solid var(--ln); }
.gbox h3 .gn { font-size:15px; }
.grow { padding:0 12px; height:40px; font-size:16px; font-weight:600; border-bottom:1px solid #212c35; }
.grow:hover { background:#1c2731; }
.grow .gc { color:var(--mk,#8fb8dc); font-size:14px; font-weight:600; letter-spacing:-.03em; flex-basis:46px; }
.grow .ge { font-size:14px; font-weight:400; }
.grow .gd { font-size:15px; font-weight:600; font-variant-numeric:tabular-nums; }
.grow .qtag { border:0; padding:0; font-size:14px; font-weight:500; }
.qtag.q4 { color:var(--sub); }
/* 7 · 그 밖의 표 */
.chartbox { background:none; border-color:var(--ln); }
.scroll { border-color:var(--ln); }
/* ── 나머지 화면(12/24 회원님: 현황판 「나」 카드 · 테마별 · 일자별) ── */
h2 { display:flex; align-items:flex-end; gap:14px; border:0; padding:0; margin:64px 0 18px; font-size:38px; font-weight:800; letter-spacing:-.035em; line-height:1.15; }
h2 .meta { font-size:18px; letter-spacing:0; line-height:1.5; color:var(--sub); padding-bottom:2px; }
.sg { display:flex; flex:none; border:1px solid #3a4a57; margin-left:auto; letter-spacing:0; }
.sg button { display:flex; align-items:center; gap:8px; height:46px; margin:0; padding:0 20px; border:0; border-right:1px solid #3a4a57; background:none; color:var(--sub);
  font-family:inherit; font-size:17.5px; font-weight:600; line-height:1; white-space:nowrap; cursor:pointer; }
.sg button:last-child { border-right:0; }
.sg button:hover { color:#fff; }
.sg button.on { background:#22303c; color:#fff; font-weight:800; box-shadow:inset 0 -3px 0 var(--a3); }
/* 시장 현황판 — 업종 하나가 카드 하나, 윗줄 색 = 상태 */
.bdg { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; font-variant-numeric:tabular-nums; }
.bdk { background:#18212a; padding:15px 18px 14px; border-top:3px solid var(--c); min-width:0; }
.bdk .t { display:flex; align-items:baseline; justify-content:space-between; gap:10px; }
.bdk .t b { font-size:21px; font-weight:700; color:#fff; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.bdk .t i { font-style:normal; font-size:36px; font-weight:800; letter-spacing:-.03em; line-height:1; }
.bdk .s { display:flex; gap:14px; margin-top:5px; font-size:16px; font-weight:600; color:var(--sub); white-space:nowrap; }
.bdk .s b { font-weight:700; color:var(--c); }
.bdk .s i { font-style:normal; }
.bdk svg { display:block; width:100%; height:44px; margin:8px 0; }
.bdk .c { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; }
.bdk .c > div { cursor:pointer; font-size:15.5px; font-weight:600; color:#fff; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.bdk .c > div:hover { color:var(--a3); }
.bdk .c i { display:block; font-style:normal; font-size:17px; font-weight:700; }
/* 테마별 발표일 */
.groups { grid-template-columns:repeat(3,minmax(0,1fr)); gap:30px 28px; border:0; margin:0; }
.gbox { border:0; }
.gbox h3 { display:flex; align-items:baseline; justify-content:space-between; background:none; padding:0 2px 10px; border-bottom:2px solid #4a5a67; font-size:23px; font-weight:800; }
.gbox h3 .gn { font-size:16px; font-weight:600; }
.grow, .grow:last-child { gap:10px; height:47px; padding:0 2px; font-size:19px; font-weight:700; border-bottom:1px solid #212c35; }
.grow .gc { flex:0 0 76px; font-size:16px; overflow:hidden; text-overflow:ellipsis; }
.grow .gd { font-size:19px; font-weight:700; }
.grow .gd small { display:inline-block; width:15px; margin-left:8px; font-size:15.5px; font-weight:600; color:var(--sub); }
.grow .gd.past { font-weight:600; }
.gmore { display:flex; gap:20px; }
.gmore button { height:42px; padding:0 2px; border:0; background:none; color:var(--sub); font-family:inherit; font-size:16px; font-weight:600; line-height:1; cursor:pointer; }
.gmore button:hover { color:var(--a3); }
/* 일자별 발표 건수 — 11주씩, 옆으로 밀지 않는다. 참고용이라 낮게(회원님 12/24 "너무 위아래로 큰거같은데") */
.dyw { display:flex; }
.dyc { flex:1 1 0; min-width:0; border-left:1px solid #212c35; cursor:pointer; }
.dyc .b { display:flex; align-items:flex-end; gap:3px; height:138px; padding:0 4px; border-bottom:1px solid #4a5a67; }
.dyc .b > div { flex:1 1 0; min-width:0; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; cursor:pointer; }
.dyc .b b { flex:none; font-size:15px; font-weight:700; letter-spacing:-.04em; line-height:16px; white-space:nowrap; color:#fff; }
.dyc .b i { flex:none; display:block; width:100%; background:var(--a2); }
.dyc p { margin:0; padding-top:7px; text-align:center; font-size:17px; font-weight:700; line-height:1.4; white-space:nowrap; letter-spacing:-.02em; }
.dyc p small { display:block; font-size:15.5px; font-weight:600; color:var(--sub); }
.dyc:hover { background:#141b22; }
.dyc.on .b i { background:var(--a3); } .dyc.on .b b, .dyc.on p { color:var(--a3); }
/* ── 실적 비교 「나」(12/24) — 왼쪽: 회사마다 사업부·지역 매출(비중·매출·YoY), 오른쪽: 비교 차트. 줄을 누르면 옆 차트에 선이 붙는다 ── */
#cmpSec { display:grid; grid-template-columns:minmax(0,1fr); }
#cmpSec.on { grid-template-columns:560px minmax(0,1fr); gap:0 30px; align-items:start; }
#cmpSec:not(.on) .cmprt { display:none; }
#cmpSec .cmpfind { max-width:none; }
#cmpSec .cmpfind input[type=search] { width:100%; height:58px; box-sizing:border-box; padding:0 20px; font-size:19px; border:1px solid #3a4a57; background:#0a0d12; }
.cmpcards { gap:12px; margin:14px 0 0; }
.cmpcards:empty { margin:0; }
.cmpcard { border:0; background:#18212a; padding:16px 18px 12px; font-variant-numeric:tabular-nums; }
.cmphd { gap:11px; margin:0 0 6px; font-size:24px; }
.cmphd b { font-weight:800; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.cmphd .dim { font-size:17px; font-weight:700; color:var(--mk); }
.cmphd .cmpx { flex:none; border:0; padding:6px 0 6px 10px; font-family:inherit; font-size:16px; font-weight:600; color:var(--sub); }
.cmplb { display:flex; justify-content:space-between; margin-top:12px; padding-bottom:4px; border-bottom:1px solid #3a4a57; font-size:15.5px; font-weight:600; color:var(--sub); }
.cmpr { display:grid; grid-template-columns:18px minmax(0,1fr) 84px 50px 88px 70px; align-items:center; width:100%; height:38px; margin:0; padding:0; border:0; border-bottom:1px solid #24303a;
  background:none; color:#fff; font-family:inherit; font-size:17.5px; font-weight:600; font-variant-numeric:tabular-nums; text-align:right; cursor:pointer; }
.cmpr:hover { background:#1e2934; }
.cmpr::before { content:''; width:11px; height:11px; box-sizing:border-box; border:2px solid #56687a; }
.cmpr .nm { text-align:left; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; padding-right:8px; }
.cmpr .w { height:9px; background:#26323d; } .cmpr .w i { display:block; height:9px; background:#7d909f; }
.cmpr .s { font-weight:800; }
.cmpr .up { color:#ff5c5c; font-weight:700; } .cmpr .dn { color:#4c9aff; font-weight:700; }
.cmpr.tot { height:44px; font-size:19px; font-weight:700; }
.cmpr.on::before, .cmpr.on .w i { background:var(--c); border-color:var(--c); }
.cmpr.on .nm { color:var(--c); font-weight:800; }
.cmpr.old .o { grid-column:3 / -1; color:var(--mute); font-size:15.5px; }
.cmpold { height:36px; padding:0; border:0; background:none; color:var(--mute); font-family:inherit; font-size:15.5px; font-weight:600; cursor:pointer; }
.cmpold:hover { color:var(--a3); }
.cmprt .cmpsel { flex-wrap:nowrap; gap:0; margin:0 0 6px; border:1px solid var(--ln); }
.cmprt .cmppair { display:flex; flex:1 1 auto; gap:0; margin:0; border-right:1px solid var(--ln); }
.cmprt .cmppair:last-child { border-right:0; }
.cmprt .cmpb, .cmprt .cmppair .cmpb + .cmpb { flex:1 1 auto; height:50px; padding:0 6px; border:0; background:none; color:var(--sub); font-size:17.5px; font-weight:600; white-space:nowrap; }
.cmprt .cmpb:hover { color:#fff; }
.cmprt .cmpb.on { background:#22303c; color:#fff; font-weight:800; box-shadow:inset 0 -3px 0 var(--a3); }
#cmpOut .finwrap { margin:0; padding:0; border:0; }
.sg:empty { display:none; }
@media (max-width:1600px) { #cmpSec.on { grid-template-columns:470px minmax(0,1fr); gap:0 24px; } .cmpr { grid-template-columns:18px minmax(0,1fr) 44px 46px 80px 76px; font-size:16.5px; }
  .cmprt .cmpb, .cmprt .cmppair .cmpb + .cmpb { font-size:16px; padding:0 4px; } }
/* ── 기다리는 창의 윤곽 · 서버 끊김 한 줄(1/2) ── */
.mdwait #mdFin { min-height:620px; margin-top:20px; background:linear-gradient(#1b232c,#1b232c) 0 0/100% 56px no-repeat, linear-gradient(#1b232c,#1b232c) 0 84px/49% 210px no-repeat,
  linear-gradient(#1b232c,#1b232c) 100% 84px/49% 210px no-repeat, linear-gradient(#1b232c,#1b232c) 0 330px/220px 30px no-repeat, linear-gradient(#1b232c,#1b232c) 0 380px/100% 240px no-repeat; }
#rtDown { position:fixed; z-index:60; left:0; right:0; bottom:0; padding:9px; background:#3a2414; border-top:1px solid #ED7D31; color:#fff; text-align:center; font-size:17px; font-weight:700;
  transform:translateY(102%); visibility:hidden; transition:transform .3s, visibility 0s .3s; }
#rtDown.on { transform:none; visibility:visible; transition:transform .3s; }
</style>
</head>
<body>
<header class="topbar"><div class="in">
<h1><span class="mark" aria-hidden="true"></span>Earning <span class="jp">Samurai</span>
    <span class="byline">by CB</span></h1>
<div class="find">
  <span class="mag" aria-hidden="true"></span>
  <input type="search" id="fq" autocomplete="off" spellcheck="false"
         aria-label="종목 검색" aria-autocomplete="list" aria-controls="fqList"
         placeholder="종목 검색">
  <div class="fqlist" id="fqList" hidden></div>
</div>
</div></header>

<nav class="samurai-nav" aria-label="어닝사무라이 메뉴">
  <a href="./" aria-current="page">실적 캘린더</a>
  <a href="#cmpMeta">실적 비교</a>
  <a href="#mnMeta">일본 월매출</a>
  <a href="#bdMeta">시장 현황판</a>
  <a href="trade/">수출입</a>
</nav>
<div class="wrap">

<section class="feed" id="feed" aria-label="방금 실적을 발표한 회사">
  <div class="fdhead">방금 발표<button type="button" class="fdmeta" id="fdMeta"></button></div>
  <div class="fdlist" id="fdList"></div>
</section>

<div class="lab">주간 캘린더</div>
<div class="weeknav">
  <div class="wtitle">
    <div class="wlabel" id="wLabel">—</div>
    <div class="wsum" id="wSum"></div>
    <select id="wPick" autocomplete="off" aria-label="주 고르기"></select>
  </div>
  <div class="wmove">
    <button class="btn ar" id="wPrev" aria-label="이전 주" title="이전 주"></button>
    <button class="btn ar" id="wNext" aria-label="다음 주" title="다음 주"></button>
    <button class="btn" id="wToday">이번 주</button>
  </div>
  <span class="spacer"></span>
  <span class="mpick" id="calMkts"></span>
  <select id="fCap" autocomplete="off" title="시가총액으로 거릅니다. 캘린더와 표에 함께 적용됩니다."></select>
</div>
<div class="cal" id="cal"></div>

<h2>일자별 발표 건수 <span class="meta" id="dyMeta"></span><span class="sg" id="dyTabs"><button type="button" data-dy="-9">‹ 이전</button><button type="button" data-dy="0">이번 주</button><button type="button" data-dy="9">다음 ›</button></span></h2>
<div class="dyw" id="bars"></div>

<h2>실적 비교 <span class="meta" id="cmpMeta">단위: mil USD</span><span class="sg" id="cmpTabs"></span></h2>
<section id="cmpSec">
<div class="cmplf">
  <div class="cmpfind"><input type="search" id="cmpQ" placeholder="회사 더하기" aria-label="비교할 회사 찾기" autocomplete="off" spellcheck="false">
    <div class="fqlist" id="cmpList" hidden></div></div>
  <div class="cmpcards" id="cmpCards"></div>
</div>
<div class="cmprt">
  <div class="cmpsel" id="cmpCtl"></div>
  <div id="cmpOut"></div>
</div>
</section>

<h2>일본 월매출 <span class="meta" id="mnMeta"></span></h2>
<div id="mnTop"></div>
<div class="tools">
  <input type="search" id="mnQ" placeholder="회사·코드 검색 — 뷰셀 / 7685 / 라운드원" autocomplete="off">
  <select id="mnCap" autocomplete="off">
    <option value="0" selected>시총 가리지 않기</option>
    <option value="0.5">시총 5,000억원 이상</option>
    <option value="1">1조원 이상</option>
    <option value="3">3조원 이상</option>
  </select>
  <label class="chk"><input type="checkbox" id="mnNum" autocomplete="off" checked>수치 있는 종목만</label>
  <span class="count" id="mnCnt"></span>
</div>
<div class="mnbar" role="tablist" aria-label="월매출 보기">
  <button type="button" role="tab" data-mnview="compare" aria-selected="true">월매출 비교</button>
  <button type="button" role="tab" data-mnview="ov" aria-selected="false">해외 월매출</button>
  <button type="button" role="tab" data-mnview="audit" aria-selected="false">수집 점검</button>
  <select id="mnSort" autocomplete="off" aria-label="월매출 정렬"><option value="cap">시총 큰 순</option><option value="cap-asc">시총 작은 순</option><option value="month" disabled>월 제목을 눌러 정렬</option><option value="name">기업명 순</option><option value="coverage">수집 개월 순</option></select>
</div>
<div id="mnList"></div>

<h2>시장 현황판 <span class="meta" id="bdMeta">지수 대비 3개월 강한 순</span><span class="sg" id="bdTabs"></span></h2>
<div class="board" id="board"></div>

<h2>테마별 발표일 <span class="meta" id="gMeta"></span><span class="sg" id="gTabs"></span></h2>
<div id="groups"></div>

<!-- 7 전체 종목 표 · 맨 아래 출처·설명 글은 지웠다(회원님 11/29 "이런 거 다 없애버려"). 그리는 코드는 요소가 없으면 그냥 넘어간다. -->
</div>

<div class="mdback" id="mdBack" hidden>
  <div class="md" role="dialog" aria-modal="true">
    <div class="mdhd">
      <p class="mt" id="mdTitle"></p>
      <p class="ms" id="mdSub"></p>
      <div class="mdtabs" id="mdTabs" hidden><button type="button" data-p="fin" class="on">실적</button><button type="button" data-p="cc">컨콜</button></div>
      <button type="button" class="phx" id="mdX">닫기</button>
    </div>
    <dl id="mdList"></dl>
    <div id="mdFin"></div>
    <div id="mdCC" hidden></div>
    <div class="mact">
      <a class="btn" id="mdLink1" target="_blank" rel="noopener">종목정보</a>
      <a class="btn" id="mdLink2" target="_blank" rel="noopener">공시</a>
      <button class="btn" id="mdClose">닫기 (ESC)</button>
    </div>
  </div>
</div>
<div class="phlayer phfabl" id="phFabL"><button class="phfab" id="phFab" aria-label="종목 검색">🔎</button></div>
<div class="phlayer phfind" id="phFindL" hidden>
  <div class="phpanel">
    <div class="phbar">
      <input type="search" id="phq" autocomplete="off" spellcheck="false" enterkeyhint="search"
             placeholder="종목 검색">
      <button id="phqX">닫기</button>
    </div>
    <div class="phres" id="phRes"></div>
  </div>
</div>

<script id="app" type="text/plain">
/* ══════════════════════════════════════════════════════════════
   글로벌 실적발표 캘린더 — 렌더링
   행은 배열로 들어온다. 자리 뜻:
     0 날짜  1 코드  2 한글명  3 결산기  4 분기  5 업종  6 거래소
     7 원문  8 변환등급  9 시장(jp/us/hk)  10 발표시각  11 시총(십억$)
   종목 하나를 가리키는 열쇠는 코드가 아니라 '시장:코드' 다.
   일본 8035 와 홍콩 08035 는 다른 회사다.
   ══════════════════════════════════════════════════════════════ */
const D = ES_D;
let D_FULL = false;                       // 뒤쪽 자료까지 다 왔나 — esFull 이 켠다
/* ── 회사별 자료는 누를 때 받는다(12/24 — docs/notes/screen.md 「빨리 열기」) ──
   D.lz 가 있으면 가벼운 판이다: fin·seg·geo… 는 data/co/<번호>.json 조각에 있고(lite_page.py), 처음엔 회사마다 마지막 분기만 안다.
   **회사 자료(D.fin[k].points·D.seg[k]…)를 쓰는 새 코드는 coReady(k) 를 보고 아니면 coNeed(k).then(…) 으로 받은 뒤 그린다.**
   서버가 그림 찍는 페이지처럼 통짜로 실려 온 판(lz 없음)에서는 coReady 가 늘 참이다. */
const LZ = D.lz || null, LZ_ST = {};      // 조각 번호 → 1(받음) · Promise(받는 중)
const lzNo = k => { let h = 0; for (let i = 0; i < k.length; i++) h = (h * 31 + k.charCodeAt(i)) % 65521; return h % LZ.v.length; };
const coReady = k => !LZ || LZ_ST[lzNo(k)] === 1;
function coNeed(k, pr) {
  if (coReady(k)) return Promise.resolve();
  const n = lzNo(k), get = again => fetch('./data/co/' + (n < 16 ? '0' : '') + n.toString(16) + '.json?v=' + LZ.v[n], { priority: pr || 'high' })
    .then(r => r.ok ? r.json() : Promise.reject(r.status))
    .catch(e => again ? new Promise(ok => setTimeout(ok, 700)).then(() => get(0)) : Promise.reject(e));
  return LZ_ST[n] = LZ_ST[n] || get(1).then(j => {
    for (const c in j) for (const x in j[c]) (D[x] = D[x] || {})[c] = j[c][x];
    LZ_ST[n] = 1;
    RTC.splice(0).forEach(e => { if (coReady(e.mkt + ':' + e.code)) { try { rtCo(e); } catch (_) {} } else RTC.push(e); });   // 자료보다 먼저 온 실시간 실적
  }).catch(e => { LZ_ST[n] = 0; throw e; });
}
/* 첫 화면이 다 뜨면 나머지 회사 자료를 뒤에서 조용히 받아 둔다(회원님 12/29 "회사 누를때 빠른게 중요한건데") — 누르는 순간엔 이미 와 있게.
   보이는 주의 회사부터. 급한 것(누른 회사)이 먼저 가게 한 번에 셋씩, 낮은 순위로 받는다. 데이터 아끼기를 켠 기기는 안 받는다. */
function coAll() {
  if (!LZ || (navigator.connection || {}).saveData) return;
  const at = new Map(), add = k => { const n = lzNo(k); if (!at.has(n)) at.set(n, k); };
  document.querySelectorAll('#cal [data-key]').forEach(e => add(e.dataset.key));
  ROWS.concat(NODATE).forEach(r => add(keyOf(r)));
  const q = [...at.values()], next = () => {
    let k;
    while ((k = q.shift()) && coReady(k));
    if (k) mdIdle(() => coNeed(k, 'low').catch(() => {}).then(next));
  };
  next(); next(); next();
}
/* 상세창에 늘 나오는 글자들. 글꼴은 글자 묶음마다 파일이 따로라, 처음 누를 때 받으면 다 그린 창을 글꼴이 올 때마다 통째로 다시 앉힌다 —
   첫 화면 뒤에 미리 받아 둔다(기기에 남아서 한 번이면 된다). 회사 상세창 398곳 가운데 스무 곳에 하나꼴로 나오는 글자를 뽑았다(12/29). */
const MD_CH = '실적컨콜닫기시가총액원억이매출공단위장성률처정보업종목익전영대별누사산도차분년해직당순비막환나스부제조지리합계회국미중본는서라자타용재외소케주센역프수식일무준신표상아즈로다브통품진트웃돈경관바엔결고어닛유요쿄예핑마왜랬율니인에뀜드치명체동화럽잔을뉴개를욕판반의료블하토발그약랙한록터연카최러만생티크술레모오근북세금션테헬운루설등님딩구와변콩및홍포간문파임뱅코과홀디피달건양솔우너내행있권선은입룹캐쓰노태남융팅플먼털호베랜메학력들광형배방습증투급던류으거규웨련래더템네버츠질안향퍼널창르속평물함험클데음각저야애글독밀셔머커슈키받눔페';
const coHint = k => { if (k && !coReady(k)) coNeed(k).catch(() => {}); };      // 누를 것 같으면 미리
if (LZ) {
  LZ.per.forEach(x => { D[x] = {}; });
  const put = (k, v) => { D.fin[k] = { last: LZ.days[v[0]], lab: LZ.labs[v[1]] }; if (LZ.done[k]) D.fin[k].eps = { done: LZ.done[k] }; };
  LZ.at.forEach((v, i) => { if (v) put(D.rowz.co[0][i] + ':' + D.rowz.co[1][i], v); });
  for (const k in LZ.more) put(k, LZ.more[k]);
}
if (!D.fin) D.fin = D.fin0 || {};         // 통짜 판이 다 오기 전 — 이번 주 앞뒤 회사의 「발표됨」 표시에 쓸 것만 있다
const ROWS = D.rows, NOTE = D.notable;
/* 상장은 했는데 실적 발표일이 아직 없는 회사(회원님 12/1) — 달력에는 없고 검색·상세창에만 있다. 날짜 칸이 비어 있다. */
const NODATE = D.nodate || [];
const OUTSET = new Set(D.out || []);
const MKTS = D.markets, MKT = Object.fromEntries(MKTS.map(m => [m.id, m]));
/* 국기. **이모지가 아니라 그림이다** — 윈도우 기본 폰트는 국기 이모지를 못
   그려서 🇺🇸 가 그냥 'US' 라는 글자로 뜬다(맥에서는 국기로 보이니 만든 쪽은
   모르고 지나간다). 그림은 스타일시트에 한 벌만 담고 여기서는 클래스만 붙인다 —
   표에 만 줄이 넘게 들어가므로 줄마다 SVG 를 심으면 안 된다. */
const FL = m => '<span class="fl fl-' + m + '" role="img" aria-label="' +
                (MKT[m] ? MKT[m].ko : m) + '"></span>';
const LIVE = MKTS.filter(m => m.has).map(m => m.id);
const DOW = ['월','화','수','목','금','토','일'];

const keyOf = r => r[9] + ':' + r[1];
const rowOfKey = k => ROWS.find(x => keyOf(x) === k) || NODATE.find(x => keyOf(x) === k);
const noteOf = r => NOTE[keyOf(r)];

/* ── 한국 시간 ────────────────────────────────────────────────
   r[0]=현지 날짜, r[12]=한국 날짜, r[13]='HH:MM', r[14]=1이면 원본의 실제 시각.
   현지 날짜로 칸을 나누면 한국에서 볼 때 어긋난다 — 미국 장후 발표는
   한국 시각으로 다음 날 새벽이라, 현지 기준 '오늘'이 실제로는 내일이다.
   그래서 늘 한국 시간으로 보여준다(현지 시간 토글은 12/23 회원님이 빼심). */
const dateOf = r => r[12] ? r[12] : r[0];
const timeOf = r => r[13] ? r[13] + (r[14] ? '' : '경') : '';

/* 캘린더에서 이 발표가 놓일 칸.
   주말은 칸을 내주지 않는다 — 한 주에 열네 건 남짓 있을 뿐인데 칸 두 개가
   늘 비어 있어 화면만 넓어진다. 대신 **다음 월요일 칸**에 얹고 칩에
   「토」「일」을 붙여 실제로는 주말에 나온 것임을 밝힌다.
   (버크셔는 원래 토요일 아침에 발표한다. 없는 일로 만들면 안 된다.) */
const DOW_KO = ['월', '화', '수', '목', '금', '토', '일'];
function dowOf(d) { return (parse(d).getDay() + 6) % 7; }
function slotOf(r) {
  const d = dateOf(r), w = dowOf(d);
  return w < 5 ? d : addDays(d, 7 - w);
}

/* 보고 있는 시장. 여러 개를 동시에 켤 수 있다 — '미국+홍콩만' 같은 조합이 되도록.
   mkt 는 탭 하나만 켠 상태를 가리키는 값으로 남겨둔다(설명문·안내문이 이걸 본다). */
let picked = new Set(LIVE);
let mkt = '';                       // 딱 한 시장만 켜져 있으면 그 id, 아니면 ''
function syncMkt() {
  const on = [...picked];
  mkt = on.length === 1 ? on[0] : '';
}
/* 지금 켜 둔 시장들. 휴장·미수집·주목종목·막대가 전부 이걸 봐야 한다.
   'mkt 아니면 전부'로 두면 미국+홍콩만 켠 상태에서 일본 휴장이 그대로 뜬다 —
   보지도 않는 시장 때문에 "휴장"이라고 적히는 셈이라 거짓말이 된다. */
function onMkts() { return MKTS.map(m => m.id).filter(id => picked.has(id)); }

/* 지금 시장에 해당하는 행만. 시장을 바꿀 때마다 다시 만든다. */
let VIEW = [], byDate = new Map();
function reslice() {
  syncMkt();
  VIEW = picked.size === LIVE.length ? ROWS : ROWS.filter(r => picked.has(r[9]));
  byDate = new Map();
  for (const r of VIEW) {
    const d = slotOf(r);
    if (!byDate.has(d)) byDate.set(d, []);
    byDate.get(d).push(r);
  }
  // 칸 안에서는 시총 큰 순. 접혀서 12개만 보일 때 큰 게 먼저 오게 한다.
  // 시총을 모르는 종목은 뒤로 민다 — 0으로 쳐서 섞으면 큰 회사가 밀린다.
  for (const list of byDate.values())
    list.sort((a, b) => (b[11] || -1) - (a[11] || -1) ||
                        (a[13] || '').localeCompare(b[13] || '') ||
                        a[1].localeCompare(b[1]));
}

/* 수집에 성공한 날 — 시장별로 따로 본다. 미국은 받았는데 일본은 못 받은 날이
   그냥 '발표 없음'으로 보이면 안 된다. */
const okSet = {};
for (const m of LIVE) okSet[m] = new Set(D.okDays[m] || []);

/* 홍콩은 '이미 나온 공시'만 모은다(D.pastOnly). 마지막으로 받은 날 뒤가
   비어 있는 건 못 받아서가 아니라 **아직 공시가 없어서**다. 그걸 '미수집'이라
   적으면 "홍콩은 왜 내일부터 수집을 안 하나"로 읽힌다. 그래서 그 구간은
   미수집에서 빼고 '아직 공시 전'이라고 따로 적는다. */
const PAST_ONLY = new Set(D.pastOnly || []);
const lastOk = {};
for (const m of LIVE) {
  const ds = D.okDays[m] || [];
  lastOk[m] = ds.length ? ds[ds.length - 1] : '';
}
const beyond = (m, d) => PAST_ONLY.has(m) && lastOk[m] && d > lastOk[m];

/* 그 날 아직 못 받은 시장들. 비어 있으면 구멍이 없다는 뜻. */
function missing(d) {
  return onMkts().filter(m => okSet[m] && !okSet[m].has(d) && !beyond(m, d));
}
/* 아직 공시가 나올 차례가 아닌 시장들. 구멍이 아니라 성격이다. */
function notYet(d) {
  return onMkts().filter(m => okSet[m] && !okSet[m].has(d) && beyond(m, d));
}
/* 그 날의 휴장 사정. all=true 면 보고 있는 시장이 전부 쉰다.
   전체 보기에서 일본만 쉬는 날을 '휴장'이라 적으면 거짓말이 된다 —
   미국은 그날 멀쩡히 연다. 그래서 누가 쉬는지를 같이 적는다. */
function holidayInfo(d) {
  const ms = onMkts();
  const hit = ms.filter(m => D.holidays[m] && D.holidays[m][d]);
  if (!hit.length) return { text: '', all: false };
  const label = [...new Set(hit.map(m => D.holidays[m][d]))].join(' · ');
  if (hit.length === ms.length) return { text: label + ' · 휴장', all: true };
  return { text: hit.map(m => MKT[m].ko).join('·') + ' 휴장 (' + label + ')', all: false };
}

/* 원문 사명과 사전 영문명이 같은 경우가 흔하다. 같은 이름을 두 번 쓰지 않는다. */
function altOf(r) {
  const nt = NOTE[keyOf(r)];
  return [...new Set([r[7], nt ? nt[1] : ''])].filter(s => s && s !== r[2]);
}

/* 관심종목(★ 담기)은 걷어냈다. 담아 봐야 하는 일이 없었고 — 칩·표·상세창·필터
   네 군데에 ★ 를 두느라 정작 회사 이름이 잘렸다. 브라우저에만 저장되던 것이라
   지운다고 서버에서 없어질 것도 없다. */

const pad = n => String(n).padStart(2, '0');
const iso = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
const parse = s => { const [y,m,d] = s.split('-').map(Number); return new Date(y, m-1, d); };
const addDays = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); };
const esc = s => String(s).replace(/[&<>"]/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

/* r[2]=한글명, r[7]=원문, r[8]=변환등급(2 사전·1 단어사전·0 기계).
   미국처럼 원문이 곧 한글명인(= 사전에 없어 영문을 그대로 쓴) 종목은
   둘이 같으므로 한 번만 보인다. */
const nameOf = r => r[2];
const bothOf = r => r[2] === r[7] ? r[2] : r[2] + ' · ' + r[7];

/* **오늘은 화면을 열 때 정한다.** 만들 때 박아 넣으면 날이 바뀌어도 다음 빌드가
   돌 때까지 어제로 남는다. 게다가 러너는 UTC 라, **한국 시각 0시~9시 사이에는
   언제나 어제**였다 — 13일 새벽에 열었더니 12일 주가 열려 있었다.
   여는 주도 여기서 다시 고른다. 그래야 빌드가 멈춰도 달력은 넘어간다. */
D.today = iso(new Date());
const mondayOf = s => {
  const d = parse(s);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return iso(d);
};
if (D.weeks && D.weeks.length) {
  const w = mondayOf(D.today);
  D.defaultWeek = D.weeks.includes(w) ? w : D.weeks.reduce((a, b) =>
    Math.abs(parse(b) - parse(D.today)) < Math.abs(parse(a) - parse(D.today)) ? b : a);
}

let week = D.defaultWeek;

/* ── 주 네비게이션 ────────────────────────────────────────── */
const wPick = document.getElementById('wPick');
/* 주별 건수는 시장을 바꾸면 달라지므로 매번 다시 채운다. */
function fillWeeks() {
  wPick.innerHTML = D.weeks.map(w =>
    '<option value="' + w + '">' + esc(fmtWeek(w)) + '  (' + countWeek(w) + '건)</option>'
  ).join('');
}
/* 한 주는 월~금 다섯 칸이다. 주말 발표는 slotOf 가 다음 월요일로 옮겨 놓았다. */
function weekDays(w) {
  const out = [];
  for (let i = 0; i < 5; i++) out.push(addDays(w, i));
  return out;
}
function countWeek(w) {
  return weekDays(w).reduce((s, d) => s + (byDate.get(d) || []).length, 0);
}
/* 큰 날짜에는 올해면 연도를 뺀다. 고르는 목록에는 연도가 늘 있다. */
const wkTitle = w => fmtWeek(w).replace(' (' + D.today.slice(0, 4) + ')', '');
function fmtWeek(w) {
  const a = parse(w), b = parse(addDays(w, 4));
  return (a.getMonth()+1) + '/' + a.getDate() + ' ~ ' + (b.getMonth()+1) + '/' + b.getDate()
       + ' (' + a.getFullYear() + ')';
}
document.getElementById('wPrev').onclick = () => go(addDays(week, -7));
document.getElementById('wNext').onclick = () => go(addDays(week, 7));
document.getElementById('wToday').onclick = () => go(D.defaultWeek);
wPick.onchange = e => go(e.target.value);
function go(w) { week = w; renderAll(); }

/* ── 주간 캘린더 ──────────────────────────────────────────── */
const CHIP_LIMIT = 12;
const expanded = new Set();

/* 시총은 십억 달러 단위로 들어온다. 한국식으로 억/조 달러로 고쳐 읽는다.
   1 십억 달러 = 10억 달러, 1000 십억 달러 = 1조 달러. */
function capKo(b, key) {
  if (!b && !(key && liveCap(key))) return '';
  const c = key ? capNow(key, b) : null;
  if (c) b = c.usdB;
  const won = c ? c.krw : b * 1e9 * D.usdKrw;          // 원으로도 같이 적는다
  const wonKo = won >= 1e12 ? (won / 1e12).toFixed(1) + '조원'
                            : Math.round(won / 1e8).toLocaleString() + '억원';
  const usd = b >= 1000 ? (b / 1000).toFixed(2) + '조 달러'
                        : Math.round(b * 10).toLocaleString() + '억 달러';
  return usd + ' (약 ' + wonKo + ')' + (c && c.live ? ' <span class="dim">· 실시간 ' + esc(c.live) + '</span>' : '');
}

/* ── 규모 필터 ────────────────────────────────────────────────
   시총은 미국 소스에만 온다. 일본·홍콩은 원본에 없어서 거를 수가 없다.
   그 행들을 조용히 지워버리면 두 시장이 통째로 사라지므로 통과시키되,
   어느 시장에 적용되지 않는지 화면에 적는다. 없는 값을 지어내지 않는다. */
/* 어제. '발표일이 지났다'를 가르는 금이다. 오늘·어제는 장후 발표가 아직
   안 나왔을 수 있으므로 확실한 것으로 치지 않는다. */
/* `toISOString()` 을 쓰면 안 된다 — parse() 가 만든 것은 **현지 자정**이라
   UTC 로 옮기면 한국에서는 하루가 더 밀린다(어제가 그저께가 된다). iso() 로 적는다. */
const yesterday = (() => {
  const d = parse(D.today); d.setDate(d.getDate() - 1);
  return iso(d);
})();

const capSel = document.getElementById('fCap');
capSel.innerHTML = '<option value="0">전체 보기 (규모 무관)</option>' +
  D.capSteps.map(s => '<option value="' + s.usdB + '">시총 ' + (s.jo < 1 ? (s.jo * 10000).toLocaleString() + '억원' : s.jo + '조원') + ' 이상</option>').join('');
/* **1조원 이상을 기본으로 연다.** 전체를 열면 껍데기 회사가 화면을 뒤덮어
   정작 볼 회사가 안 보인다. 작은 회사를 보고 싶으면 '전체 보기'를 고르면 된다. */
const capDefault = (D.capSteps.find(s => s.jo === 0.5) ||   // 5,000억원 이상으로 연다(회원님 11/03)
                    D.capSteps.find(s => s.jo === 1) || D.capSteps[0] || {}).usdB || 0;
capSel.value = String(capDefault);
const capMin = () => +capSel.value || 0;

/* 시총을 모르는 행을 어떻게 할 것인가 — 여기서 한 번 크게 뒤집혔다.
   전부 통과시키면 규모 필터를 켜도 껍데기 회사가 그대로 남는다. 그렇다고 전부
   지우면 회사가 조용히 사라진다 — 실제로 히로세전기(시총 8,828억엔)가 그렇게
   빠질 뻔했다.
   가르는 기준은 **시총이 어디서 왔는가**다. 미국은 나스닥이 캘린더와 함께 시총을
   주므로, 비어 있으면 정말 값이 없는 종목이다(SPAC·껍데기). 일본·홍콩은 따로
   받아 붙이는 거라 비어 있으면 '아직 못 받았다'는 뜻이다.
   수집률로 가르면 안 된다 — 일본 97.6%·홍콩 99.2%, 미국 85.7% 이라 거꾸로 된다. */
const CAP_INLINE = new Set(D.capInline || []);
/* 일본은 시총을 못 받은 회사 132곳이 거의 다 지방 거래소(나고야·후쿠오카·삿포로) 소형주였다(회원님 12/1: "볼만한 회사 없으면 다 버려라").
   매출 1,000억 엔 이상이거나 손으로 적어 둔 회사(D.capKeep)만 통과시킨다. 홍콩은 예전 그대로. */
const CAP_KEEP = new Set(D.capKeep || []);
const passCap = r => !capMin() ||
      (r[11] ? r[11] >= capMin() : !CAP_INLINE.has(r[9]) && (r[9] !== 'jp' || CAP_KEEP.has(r[9] + ':' + r[1])));

/* 발표 시각 배지. 미국만 값이 있다. */
function timeTag(r) {
  if (!r[10]) return '';
  return '<span class="tm ' + (r[10] === '장전' ? 'pre' : 'post') + '">' + r[10] + '</span>';
}

/* ── 발표가 이미 나왔는가 ─────────────────────────────────────
   날짜로 어림잡지 않는다. 장후 발표는 예정일 저녁에야 나오므로 '날짜가 지났으니
   발표했겠지'로 치면 반나절을 틀린다. 대신 나스닥이 준 **실제 EPS 가 찍힌 분기**와
   그 행의 결산기를 맞춰본다. 숫자가 나왔으면 발표된 것이다.
   자료가 있는 건 미국뿐이라 일본·홍콩에는 배지를 달지 않는다 — 모르는 걸 안다고
   적지 않는다. (홍콩은 애초에 '이미 나온 공시'만 모으므로 전부 지나간 발표다.) */
const MON = { jan:1, feb:2, mar:3, apr:4, may:5, jun:6,
              jul:7, aug:8, sep:9, oct:10, nov:11, dec:12 };
/* '2026년 6월 분기' -> '2026-6' */
function fyKey(fy) {
  const m = /(\d{4})\D+(\d{1,2})\s*월/.exec(fy || '');
  return m ? m[1] + '-' + (+m[2]) : '';
}
/* 'Jun 2026' -> '2Q26'. 회원님이 보는 표기법으로 맞춘다 — 차트 축과 같은 말이어야
   "이 분기가 저 막대구나"가 바로 보인다. 나스닥이 주는 'Jun 2026' 은 분기말 달이라
   그 달이 속한 분기로 읽으면 된다. */
function epsQ(p) {
  const m = /([A-Za-z]{3})\D*(\d{4})/.exec(p || '');
  const n = m && MON[m[1].toLowerCase()];
  if (!n) return p || '';
  return Math.floor((n - 1) / 3 + 1) + 'Q' + String(m[2]).slice(2);
}
/* 'Jun 2026' -> '2026-6' */
function epsKey(p) {
  const m = /([A-Za-z]{3})\D*(\d{4})/.exec(p || '');
  const n = m && MON[m[1].toLowerCase()];
  return n ? m[2] + '-' + n : '';
}
function doneInfo(r) {
  if (r[9] !== 'us') return null;
  const f = D.fin['us:' + r[1]];
  const want = fyKey(r[3]);
  const hit = f && f.eps && f.eps.done && want
    ? f.eps.done.find(x => epsKey(x.period) === want) : null;
  if (hit) return hit;
  // **나스닥 EPS 는 하루쯤 늦다.** 브링커(EAT)는 아침 8시에 8-K 를 냈는데 아홉 시간
  // 뒤에도 나스닥은 그 분기를 '발표 전(0.0)'으로 두고 있었다. SEC 에 실적 8-K 가
  // 올라왔으면 발표는 끝난 것이다 — ✓ 를 달고 원문을 잇는다. 숫자는 나중에 붙는다.
  const lv = D.live && D.live[r[1]];
  return lv && lv[0] === r[0] ? { live: 1, url: lv[1] } : null;
}

/* **발표일이 지났으면 발표된 것이다.**
   ✓ 는 '나스닥이 실제 EPS 를 실었나'로만 달고 있었다. 그런데 우리가 실적 수치를
   아직 안 받은 종목, 외국 기업처럼 나스닥이 EPS 를 안 주는 종목이 훨씬 많아서
   (지난주 미국 1,604건 중 ✓ 가 붙을 수 있는 건 832건뿐) **'우리가 모른다'와
   '발표 안 했다'가 화면에서 똑같이 보였다.** 지난 주를 열어 놓고 절반이 안 끝난
   것처럼 보이는 건 거짓말이다.

   그렇다고 날짜만으로 어림잡으면 안 된다 — 장후 발표는 예정일 저녁에야 나오므로
   당일에 '했겠지'로 치면 반나절을 틀린다. 그래서 **하루가 지난 날**만 확실한
   것으로 본다. 그 사이는 여전히 실제 EPS 가 있을 때만 ✓ 다. */
function pastDay(r) {
  const d = dateOf(r);
  return d && d < yesterday;
}

/* **방금 발표한 분기를 우리가 갖고 있나.**
   ✓ 를 나스닥 EPS(`eps.done`)로만 갈랐더니, 차트 수치는 멀쩡히 있는데 흐린 ✓ 가
   붙는 종목이 수두룩했다 — 나스닥은 외국 기업에 EPS 를 안 주고, 우리 수치는
   SEC·stockanalysis·TDnet 에서 따로 오기 때문이다. 눌러서 볼 게 있는데 "수치는
   아직"이라고 적는 건 거짓말이다.

   발표한 분기는 발표일 두어 달 앞에서 끝난다. 그러니 **우리가 가진 마지막 분기가
   발표일 100일 안쪽에서 끝났으면** 그 발표는 차트에 들어 있는 것이다. 시장마다
   결산기 표기가 달라도(일본 '3월 결산', 홍콩 영어 한 문장) 이 방법은 통한다. */
function haveNumbers(r) {
  const f = D.fin[keyOf(r)];
  if (!f || !f.last) return false;
  const d = parse(dateOf(r));
  d.setDate(d.getDate() - 100);
  return f.last >= d.toISOString().slice(0, 10);
}

/* EPS 가 '$1.85' 처럼 기호를 달고 올 때가 있다. 숫자만 뽑는다. */
function num(v) {
  const n = parseFloat(String(v == null ? '' : v).replace(/[^0-9.\-]/g, ''));
  return isFinite(n) ? n : null;
}
/* 예상 대비 몇 %. 예상이 0 이면 나눌 수 없으니 비운다. */
function surprise(a, c) {
  a = num(a); c = num(c);
  if (a === null || !c) return '';
  const p = ((a - c) / Math.abs(c)) * 100;
  return '<em class="' + (p >= 0 ? 'up' : 'dn') + '">' + (p >= 0 ? '▲' : '▼') +
         Math.abs(p).toFixed(0) + '%</em>';
}

function chip(r) {
  const k = keyOf(r), t = timeOf(r);
  const dn = doneInfo(r);
  // 발표가 끝났으면 ✓ 를 시각 자리에 넣는다. 칸을 하나 더 만들면 그만큼 회사 이름이
  // 잘려서, 정작 무슨 회사인지 안 보이게 된다.
  const past = pastDay(r);
  // 앞으로 발표할 것에 ✓ 를 달면 안 된다. 지난 분기 수치를 갖고 있다는 이유로
  // 다음 주 발표에 ✓ 가 붙으면 그게 제일 헷갈린다. 날짜가 지난 것만 본다.
  // **오늘 발표도 끝났으면 ✓**(11/02 회원님: "발표된 회사가 아직 미발표로 뜬다"). 일본·홍콩 줄 중 실제 공시 시각이 찍힌 것
  // (TDnet·HKEXnews — 공시가 나와야 생기는 줄)은 그 자체가 발표 완료다. 어느 시장이든 방금 발표한 분기 숫자를 이미 가졌으면 완료다.
  const today_ = dateOf(r) <= D.today;
  const got = dn || (past && haveNumbers(r)) || (today_ && haveNumbers(r)) ||
              (today_ && (r[9] === 'jp' || r[9] === 'hk') && r[14] === 1);
  const badge = got
    ? '<span class="tm ok" title="실적이 나왔습니다. 눌러보세요.">' + (t || '발표') + '</span>'
    : past
    ? '<span class="tm over" title="발표일이 지났습니다. 수치는 아직 못 받았습니다.">발표</span>'
    : t ? '<span class="tm ' + (r[14] ? 'exact' : 'approx') + '">' + t + '</span>'
        : timeTag(r);
  // 주말 발표는 다음 월요일 칸에 얹혀 있다. 실제 요일을 칩에 적는다.
  const wd = dowOf(dateOf(r));
  const we = wd >= 5
    ? '<span class="we" title="' + dateOf(r) + ' (' + DOW_KO[wd] + ') 발표">' +
      DOW_KO[wd] + '</span>' : '';
  return '<button class="chip m-' + r[9] +
         (got ? ' done' : '') +
         '" data-key="' + esc(k) + '" data-date="' + dateOf(r) + '">' +
         (mkt ? '' : FL(r[9])) + we +
         '<span class="cd">' + esc(r[1]) + '</span>' +
         '<span class="cn' + (r[8] === 0 ? ' guess' : '') + '" title="' + esc(bothOf(r)) +
         '">' + esc(nameOf(r)) + '</span>' + badge +
         (r[11] ? '<span class="cc">' + capShort(r[11]) + '</span>' : '') +
         '</button>';
}

/* 칩에 넣을 짧은 시총 표기. 조원 단위로만 적는다. */
function capShort(b) {
  const jo = b * 1e9 * D.usdKrw / 1e12;
  return jo >= 100 ? Math.round(jo) + '조' : jo.toFixed(jo < 10 ? 1 : 0) + '조';
}

function renderCal() {

  /* 아직 한 번도 수집하지 않은 시장. 빈 칸 일곱 개를 늘어놓으면 '발표가 없는 주'로
     읽힌다. 그건 사실이 아니므로 칸 대신 사유를 낸다. */
  if (mkt && !MKT[mkt].has) {
    const cal = document.getElementById('cal');
    cal.className = 'cal none';
    cal.innerHTML = '<div class="nodata">' + FL(mkt) + ' ' + esc(MKT[mkt].ko) +
      ' 일정은 아직 수집하지 않았습니다.' +
      '<span>저장소에서 <b>python ' + esc(MKT[mkt].scraper) + '</b> 을 돌린 뒤 ' +
      '<b>python build.py</b> 로 다시 만들면 이 자리에 채워집니다.</span></div>';
    document.getElementById('wLabel').textContent = wkTitle(week);
    document.getElementById('wSum').textContent = '미수집';
    wPick.value = D.weeks.includes(week) ? week : '';
    document.getElementById('wPrev').disabled = false;
    document.getElementById('wNext').disabled = false;
    return;
  }

  const shown = weekDays(week);
  const cal = document.getElementById('cal');
  cal.className = 'cal';

  let total = 0, bigTotal = 0;
  cal.innerHTML = shown.map(d => {
    // 규모 필터를 제일 먼저 건다. 칸 위의 건수도 걸러진 뒤 숫자여야
    // '이 날 몇 건 보이는지'와 맞는다.
    const list = (byDate.get(d) || []).filter(passCap);
    total += list.length;

    const dow = dowOf(d);
    const isToday = d === D.today;
    const hol = holidayInfo(d);
    const closed = hol.all && !list.length;

    // 시총 큰 순으로 이미 정렬돼 있다. 앞에서부터 자르면 큰 회사가 남는다.
    const key = week + d;
    const open = expanded.has(key);
    const shownList = open ? list : list.slice(0, CHIP_LIMIT);

    let body;
    if (!list.length) {
      let why = '';
      const miss = missing(d), soon = notYet(d);
      if (hol.text) why = '<span class="why">' + esc(hol.text) + '</span>';
      else if (miss.length) why = '<span class="why">미수집 구간 · ' +
        miss.map(m => MKT[m].ko).join('·') + '</span>';
      else if (soon.length) why = '<span class="why">' +
        soon.map(m => MKT[m].ko).join('·') + ' 아직 공시 전</span>';
      body = '<div class="empty">발표 없음' + why + '</div>';
    } else {
      const miss = missing(d), soon = notYet(d);
      // 상위 종목만 빨갛게 칠하던 것은 걷어냈다 — 회원님 지시다. 칩의 색은
      // 순위가 아니라 **시장 구분**(왼쪽 띠·코드색·옅은 배경)에만 쓴다.
      // 시총 순서 자체는 정렬이 이미 말해 준다.
      body = (hol.text ? '<div class="dsec gap">' + esc(hol.text) + '</div>' : '') +
             shownList.map(r => chip(r)).join('') +
             (list.length > CHIP_LIMIT
               ? '<button class="more" data-key="' + key + '">' +
                 (open ? '접기' : '+' + (list.length - CHIP_LIMIT) + '개 더 보기') + '</button>'
               : '') +
             /* 한 시장은 받았고 다른 시장은 못 받은 날. 목록이 차 있어도
                다 받은 날처럼 보이면 안 된다. */
             (miss.length ? '<div class="dsec gap">' +
                miss.map(m => MKT[m].ko).join('·') + ' 미수집</div>' : '') +
             (soon.length ? '<div class="dsec gap">' +
                soon.map(m => MKT[m].ko).join('·') + ' 아직 공시 전</div>' : '');
    }

    return '<div class="day' + (isToday ? ' today' : '') + (closed ? ' closed' : '') + '">' +
      '<div class="dh"><span class="dow">' + DOW[dow] + '</span>' +
      '<span class="dnum">' + parse(d).getDate() + '</span>' +
      (isToday ? '<span class="todaytag">오늘</span>' : '') +
      '<span class="dcnt"><b>' + list.length + '</b>건</span></div>' +
      '<div class="dbody">' + body + '</div></div>';
  }).join('');

  document.getElementById('wLabel').textContent = wkTitle(week);
  document.getElementById('wSum').textContent =
    total.toLocaleString() + '건';
  wPick.value = D.weeks.includes(week) ? week : '';

  const wi = D.weeks.indexOf(week);
  document.getElementById('wPrev').disabled = wi === 0;
  document.getElementById('wNext').disabled = wi === D.weeks.length - 1;
}

/* ── 주목종목 그룹 ────────────────────────────────────────── */
/* ── 월매출(月次) ──────────────────────────────────────────────────
   일본 회사가 분기 실적과 **별개로** 매달 내는 매출·KPI 속보. 여기 담긴 것은
   '언제 무엇을 냈나'이고 숫자는 첨부 PDF 안에 있다 — 그 PDF 가 CID 인코딩이라
   표준 라이브러리로는 글자가 안 나와서, 숫자를 지어내지 않고 링크를 건다.
   줄 모양: [날짜, 시각, 코드, 한글명, 원문명, 대상월, 달정확도, 제목, 첨부, 시총] */
const MN = D.monthly || [];
const MNUM = D.monthlyNum || {};

/* 다음 발표일 어림. **확정이 아니라 예상이다** — 회사가 월매출 예정일을 공식으로
   내는 일은 드물어서 과거 발표일의 패턴으로 짚는다. 발표일이 셋은 쌓여야 한다
   (둘로는 우연과 규칙을 못 가른다). 주말에 떨어지면 다음 평일로 민다. */
function mnNext(dates) {
  if (dates.length < 3) return null;
  const dom = dates.map(d => +d.slice(8, 10)).sort((a, b) => a - b);
  const med = dom[dom.length >> 1];
  const last = parse(dates[dates.length - 1]);
  const d = new Date(last.getFullYear(), last.getMonth() + 1, med);
  while (d.getDay() === 0 || d.getDay() === 6) d.setDate(d.getDate() + 1);
  return iso(d);
}

/* 캘린더에 오른 일본 종목이면 그 종목의 가장 최근 발표 날짜를 준다.
   상세창을 여는 데 쓴다 — 목록에 뜬 회사는 어디서든 눌려야 한다는 규칙이다. */
const mnDate = new Map();
for (const r of D.rows) {
  if (r[9] !== 'jp') continue;
  const k = r[1], cur = mnDate.get(k);
  if (!cur || Math.abs(parse(r[0]) - parse(D.today)) < Math.abs(parse(cur) - parse(D.today)))
    mnDate.set(k, r[0]);
}

function mnFmtJPY(v) {
  /* 소수점은 쓰지 않는다. 큰 금액도 억엔 단위 정수로 반올림해 한눈에 읽는다.
     **원화로 환산하지 않는다.** 몇 달치를 오늘 환율로 바꾸면 매출 흐름이
     아니라 환율 흐름이 된다(실적 차트와 같은 규칙). */
  if (v == null) return '';
  const a = Math.abs(v);
  if (a >= 1e8) return Math.round(v / 1e8).toLocaleString() + '억엔';
  if (a >= 1e6) return Math.round(v / 1e6).toLocaleString() + '백만엔';
  return Math.round(v).toLocaleString() + '엔';
}

/* 달별 막대. 금액이 있으면 금액을 그리고 전년비를 막대 위에 적는다.
   금액 없이 전년비만 내는 회사가 많아서(소매업이 특히), 그때는 100 을 기준선으로
   놓고 **위아래로** 그린다 — 0 부터 그리면 95% 와 105% 가 거의 같은 높이가 되어
   좋아졌는지 나빠졌는지가 안 보인다. */
/* **모든 카드가 같은 축을 쓴다 — 2024년 1월부터 가장 최근 달까지.**
   카드마다 제 자료의 첫 달부터 그리면 옆 카드와 달이 어긋나 나란히 놓고
   비교할 수가 없고, 빠진 달을 건너뛰고 붙여 그리면 2월 다음이 5월인데도
   옆칸에 서서 구멍이 안 보인다(전년동월비 선도 이어진 것처럼 거짓말을 한다).
   축을 달로 고정하면 있는 달은 있는 자리에, 없는 달은 빈자리로 보인다. */
const MN_KEY = p => (+p.slice(0, 4)) * 12 + (+p.slice(5, 7)) - 1;
const MN_A = MN_KEY('2024-01');
const MN_B = (() => {
  const today = D.today || new Date().toLocaleDateString('sv-SE');
  return Math.max(MN_KEY('2026-08'), MN_KEY(today.slice(0,7)) - 1);
})();

function mnRecentDense(src, count=24) {
  const rows = (src || []).filter(r => r && /^20\d{2}-\d{2}$/.test(r[0]))
                          .sort((a,b) => a[0].localeCompare(b[0]));
  if (!rows.length) return {m:[], a:MN_A};
  const z = MN_KEY(rows[rows.length - 1][0]);
  const a = z - count + 1;
  const m = new Array(count).fill(null);
  for (const r of rows) {
    const i = MN_KEY(r[0]) - a;
    if (i >= 0 && i < count) m[i] = r;
  }
  return {m, a};
}

function mnChart(src, cur) {
  if (!src || !src.length) return '';
  // 상세창은 **최근 24개월**을 한 화면에 촘촘하게 본다.
  // 가로 스크롤은 만들지 않고 막대/라벨 간격을 줄여 2년 추세를 한 번에 본다.
  const dense = mnRecentDense(src, 24);
  const m = dense.m, A = dense.a, n = m.length;
  if (!n) return '';
  const hasRev = m.some(r => r && r[1] != null);

  const W = 1000, L = 30, R = 12;
  const CW = (W - L - R) / n;
  const B = hasRev ? 72 : 62;
  const T = hasRev ? 38 : 34;
  const H = hasRev ? 310 : 286;
  const base = H - B;
  const cx = i => L + CW * i + CW / 2;
  const bw = Math.min(30, CW * .68);
  const at = i => m[i];

  const tip = i => m[i][0].slice(2).replace('-', '/') + ' ' +
        (m[i][1] != null ? (cur === 'USD' ? Math.round(m[i][1]).toLocaleString() + '달러' : mnFmtJPY(m[i][1])) : '') +
        (m[i][2] != null ? (m[i][1] != null ? ' · ' : '') +
                           ((m[i][2] - 100) >= 0 ? '+' : '') +
                           Math.round(m[i][2] - 100) + '%' : '');

  const pct = i => {
    const v = at(i) && m[i][2];
    if (v == null) return null;
    const d = v - 100;
    const n = Math.round(d);
    return [(n >= 0 ? '+' : '') + n + '%', n >= 0 ? 'up' : 'dn'];
  };

  let body = '';
  if (hasRev) {
    const mx = Math.max(...m.map(r => (r && r[1]) || 0), 1);
    const u = cur === 'USD' ? (mx >= 1e8 ? ['백만달러', 1e6] : ['만달러', 1e4])
            : mx >= 1e8 ? ['억엔', 1e8]
            : mx >= 1e6 ? ['백만엔', 1e6] : ['엔', 1];
    body += '<text class="unit" x="' + L + '" y="16">월매출 ' + u[0] +
            ' · 최근 24개월 · 막대 위 금액 / 아래 YoY</text>';

    for (let i = 0; i < n; i++) {
      const v = at(i) && m[i][1];
      if (v == null) continue;
      const h = Math.max(2, (base - T) * (v / mx));
      body += '<rect class="bar' + (m[i][3] ? ' back' : '') +
              (i === n - 1 ? ' latest' : '') +
              '" x="' + (cx(i) - bw / 2).toFixed(1) + '" y="' +
              (base - h).toFixed(1) + '" width="' + bw.toFixed(1) +
              '" height="' + h.toFixed(1) + '" rx="3"><title>' + tip(i) +
              '</title></rect>';
      const s = v / u[1];
      body += '<text class="vl' + (i === n - 1 ? ' latest' : '') +
              '" x="' + cx(i).toFixed(1) + '" y="' +
              Math.max(T - 2, base - h - 7).toFixed(1) + '" text-anchor="middle">' +
              Math.round(s).toLocaleString() +
              '</text>';
    }

    const ys = m.map(r => r && r[2]).filter(v => v != null);
    if (ys.length >= 2) {
      const lo = Math.min(...ys), hi = Math.max(...ys);
      const pad = Math.max(3, (hi - lo) * .18);
      const aa = lo - pad, bb = hi + pad;
      const yy = v => base - (base - T) * (v - aa) / Math.max(1e-6, bb - aa);
      let d = '', started = false;
      for (let i = 0; i < n; i++) {
        if (!at(i) || m[i][2] == null) { started = false; continue; }
        d += (started ? 'L' : 'M') + cx(i).toFixed(1) + ',' + yy(m[i][2]).toFixed(1);
        started = true;
      }
      if (d) body += '<path class="ln" d="' + d + '"/>';
    }
    for (let i = 0; i < n; i++) {
      const p = pct(i);
      if (!p) continue;
      body += '<text class="yv ' + p[1] + (i === n - 1 ? ' latest' : '') +
              '" x="' + cx(i).toFixed(1) +
              '" y="' + (base + 18) + '" text-anchor="middle">' + p[0] + '</text>';
    }
  } else {
    const dev = m.map(r => (r && r[2] != null) ? r[2] - 100 : null);
    const vals = dev.filter(v => v != null);
    const mx = Math.max(6, ...(vals.length ? vals.map(Math.abs) : [6]));
    const half = (base - T) / 2, mid = T + half;
    body += '<text class="unit" x="' + L + '" y="16">월매출 YoY · 최근 24개월</text>';
    body += '<line class="zero" x1="' + L + '" y1="' + mid.toFixed(1) +
            '" x2="' + (W - R) + '" y2="' + mid.toFixed(1) + '"/>';

    for (let i = 0; i < n; i++) {
      const d = dev[i];
      if (d == null) continue;
      const h = Math.max(3, half * .80 * (Math.abs(d) / mx));
      body += '<rect class="bar ' + (d >= 0 ? 'y' : 'yn') +
              (i === n - 1 ? ' latest' : '') + '" x="' +
              (cx(i) - bw / 2).toFixed(1) + '" y="' +
              (d >= 0 ? mid - h : mid).toFixed(1) + '" width="' + bw.toFixed(1) +
              '" height="' + h.toFixed(1) + '" rx="3"><title>' + tip(i) +
              '</title></rect>';
      const p = pct(i);
      body += '<text class="yv ' + p[1] + (i === n - 1 ? ' latest' : '') +
              '" x="' + cx(i).toFixed(1) + '" y="' +
              (d >= 0 ? mid - h - 8 : mid + h + 17).toFixed(1) +
              '" text-anchor="middle">' + p[0] + '</text>';
    }
  }

  for (let i = 0; i < n; i++) {
    const k = A + i, mo = k % 12 + 1, jan = mo === 1;
    const yy = String(Math.floor(k / 12)).slice(2);
    if (jan && i) {
      const x = (L + CW * i).toFixed(1);
      body += '<line class="ysep" x1="' + x + '" y1="' + (T - 10) +
              '" x2="' + x + '" y2="' + base + '"/>';
    }
    const y0 = base + (hasRev ? 42 : 34);
    const cls = 'xl' + (jan ? ' yr' : '') + (i === n - 1 ? ' latest' : '');
    body += '<text class="' + cls + '" x="' + cx(i).toFixed(1) +
            '" y="' + y0 + '" text-anchor="middle">' +
            '<tspan x="' + cx(i).toFixed(1) + '">' + yy + '년</tspan>' +
            '<tspan x="' + cx(i).toFixed(1) + '" dy="13">' + mo + '월</tspan>' +
            '</text>';
  }

  return '<svg class="mchart" viewBox="0 0 ' + W + ' ' + H +
         '" preserveAspectRatio="xMidYMid meet">' + body + '</svg>';
}

/* 해외 매출을 따로 내는 회사(12/25) — 해외만의 전년동월비를 줄 세우고, 회사 창에는 국내와 나란히 놓는다. */
const mnOv = code => (D.monthlyOv || {})[code] || [];
function mnOvVal(s, p) { const r = s && s.m.find(r => r[0] === p); return r && r[2] != null ? r[2] - 100 : null; }
/* 같은 기준(전점끼리·기존점끼리)의 국내 줄. 그런 줄이 없으면 비운다 — 다른 기준을 나란히 놓지 않는다. */
function mnOvHome(code, s) {
  const kind = b => b.includes('기존점') ? 1 : 0;
  return mnOv(code).find(h => h.k === 'home' && kind(h.b) === kind(s.b));
}
function mnOvCell(v, cls, tip, strong) {
  const n = v === null ? null : Math.round(v) || 0;
  const color = !n ? (n === null ? '#526980' : '#93a4b1') : Math.abs(v) >= 12 || strong ? '#fff' : n > 0 ? '#ffb3bc' : '#a5e3c4';
  const bg = n === null ? 'transparent' : !n ? 'rgba(120,140,155,.08)' :
    'rgba(' + (n > 0 ? '240,67,90,' : '60,160,120,') + (.08 + Math.min(Math.abs(v), 30) / 30 * .62).toFixed(2) + ')';
  return '<td class="' + (n === null ? 'no ' : '') + cls + '" style="color:' + color + ';background:' + bg + '" title="' + esc(tip) + '">' +
    (n === null ? '—' : (n > 0 ? '+' : '') + n.toLocaleString() + (strong ? '%' : '')) + '</td>';
}
const mnOvName = s => s.a + ' · ' + s.b + (s.u && s.u !== 'JPY' ? ' · ' + (s.u === 'USD' ? '달러' : s.u) : '');
let mnOvDir = 'desc', mnOvArea = false;       // mnOvArea: 합계 대신 나라·지역마다 하나
function mnOvBoard(list, months) {
  const rows = [];
  for (const x of list) {
    const seen = new Set();
    for (const s of mnOv(x.code)) if (mnOvArea ? s.k === 'ov' && s.a !== '해외 합계' && !seen.has(s.a) : s.r) { seen.add(s.a); rows.push({x, s}); }
  }
  // 최신 달은 해외 줄이 하나라도 들어온 가장 새 달
  const last = rows.map(o => o.s.m[o.s.m.length - 1][0]).sort().pop();
  if (!last) return '<div class="mnempty">조건에 맞는 월매출 종목이 없습니다.</div>';
  const z = MN_KEY(last), ms = Array.from({length:13}, (_, i) => mnPeriod(z - 12 + i));
  for (const o of rows) o.v = mnOvVal(o.s, last);
  rows.sort((a, b) => (a.v === null) - (b.v === null) || (mnOvDir === 'cap' ? b.x.cap - a.x.cap : (mnOvDir === 'asc' ? 1 : -1) * (a.v - b.v)) || b.x.cap - a.x.cap);
  const quick = (k, t) => '<button type="button" data-mnov="' + k + '"' + (mnOvDir === k ? ' class="on"' : '') + '>' + t + '</button>';
  const head = t => '<div class="mvh"><b>해외 월매출</b><span>' + new Set(rows.map(o => o.x.code)).size + '곳 · 전년동월비 % · ' + t + '</span><div class="mvt">' +
    quick('desc', '많이 는 순') + quick('asc', '많이 준 순') + quick('cap', '시총 큰 순') + '</div><div class="mvt"><button type="button" data-mnova=""' + (mnOvArea ? '' : ' class="on"') + '>회사별</button><button type="button" data-mnova="1"' + (mnOvArea ? ' class="on"' : '') + '>지역별</button></div>' + mnFormTabs() + '</div>';
  if (mnForm === 'chart') return head('5년') + mnOvCards(rows, last);
  const years = [];
  for (const p of ms.slice(0, 12)) { const y = p.slice(0, 4), e = years[years.length - 1]; if (e && e[0] === y) e[1]++; else years.push([y, 1]); }
  return head('13개월') +
    '<div class="mnboard" tabindex="0" aria-label="회사별 최근 13개월 해외 월매출 비교표"><table class="mnmatrix mnovt"><colgroup><col style="width:var(--mn-company)"><col style="width:var(--mn-area)">' +
    '<col>'.repeat(12) + '<col style="width:92px"><col style="width:92px"></colgroup><thead><tr class="mny"><th scope="col" rowspan="2">회사</th><th scope="col" rowspan="2" class="mncaphead">지역</th>' +
    years.map(y => '<th class="mnyy" colspan="' + y[1] + '">' + (y[1] < 2 ? y[0].slice(2) : y[0]) + '년</th>').join('') +
    '<th scope="col" rowspan="2" class="mnlatestcol">해외<br>' + (+last.slice(5)) + '월</th><th scope="col" rowspan="2" class="mnovhome">국내<br>' + (+last.slice(5)) + '월</th></tr><tr class="mnm">' +
    ms.slice(0, 12).map(p => '<th scope="col"' + (p.endsWith('-01') ? ' class="mnyear"' : '') + '>' + (+p.slice(5)) + '월</th>').join('') + '</tr></thead><tbody>' +
    rows.map(o => {
      const h = mnOvHome(o.x.code, o.s), tip = (s, p, v) => o.x.ko + ' · ' + mnOvName(s) + ' · ' + p + ' · ' + (v === null ? '미발표' : '전년동월비 ' + (Math.round(v * 10) / 10) + '%');
      return '<tr data-mcode="' + esc(o.x.code) + '"><th scope="row"><button class="mncompany" title="' + esc(o.x.orig) + '"><i>' + esc(o.x.code) + '</i><span>' + esc(o.x.ko) + '</span></button></th>' +
        '<td class="mncapcell mnovarea">' + esc(o.s.a) + '<small>' + esc(o.s.b) + '</small></td>' +
        ms.map((p, i) => { const v = mnOvVal(o.s, p); return mnOvCell(v, (i === 12 ? 'mnlatestcol' : p.endsWith('-01') ? 'mnyear' : ''), tip(o.s, p, v), i === 12); }).join('') +
        (v => mnOvCell(v, 'mnovhome', h ? tip(h, last, v) : '같은 기준의 국내 매출은 발표하지 않음', true))(mnOvVal(h, last)) + '</tr>';
    }).join('') + '</tbody></table></div>';
}
/* 해외 5년 카드 — 회사·지역마다 하나. 막대 모양과 눈금은 회사별 월매출 카드와 같다. */
const mnOvMap = s => new Map(s.m.map(r => [r[0], r]));
const mnFormTabs = () => '<div class="mvt"><button type="button" data-mnform="chart"' + (mnForm === 'chart' ? ' class="on"' : '') + '>차트</button><button type="button" data-mnform="table"' + (mnForm === 'table' ? ' class="on"' : '') + '>표</button></div>';
function mnOvCards(rows, last) {
  const ph = innerWidth < 760;
  return '<div class="mvc">' + rows.map(o => {
    const m = o.s.m.filter(r => r[2] != null), z = m[m.length - 1], v = z ? z[2] - 100 : null, h = z && mnOvVal(mnOvHome(o.x.code, o.s), z[0]);
    return '<button type="button" class="mvk y5 ov" data-mcode="' + esc(o.x.code) + '"><span class="t"><span><span class="n">' + esc(o.x.ko) + '</span><span class="c"><b>' + esc(o.s.a) + '</b> · ' + esc(o.s.b) +
      '</span></span><span class="v' + (v < 0 ? ' dn' : '') + '">' + (v === null ? '—' : (z[0] < last ? '<small>' + (+z[0].slice(5)) + '월</small>' : '') + mnR(v)) + '</span></span>' +
      mnY5Svg(mnOvMap(o.s), ph).replace('data-mny5', 'data-mny5="' + esc(o.s.id) + '"') +
      '<span class="h">' + (h === null || h === undefined ? '&nbsp;' : '국내 <b class="' + (h < 0 ? 'dn' : 'up') + '">' + mnR(h) + '</b>') + '</span></button>';
  }).join('') + '</div>';
}
/* 회사 창 — 국내·해외 줄을 최근 12개월로 나란히. 금액을 내는 해외 줄은 막대로도. */
function mnOvBlock(code) {
  const ss = mnOv(code);
  if (!ss.length) return '';
  const z = Math.max(...ss.map(s => MN_KEY(s.m[s.m.length - 1][0]))), ms = Array.from({length:12}, (_, i) => mnPeriod(z - 11 + i));
  const order = [...ss.filter(s => s.k === 'home'), ...ss.filter(s => s.k === 'ov')], doc = (ss.find(s => s.r) || ss[0]).doc;
  return '<div class="mndetail mnovd"><div class="finhead">국내·해외 월매출 <span class="dim">전년동월비 %</span></div><div class="mnovs"><table><thead><tr><th>지역</th><th>기준</th>' +
    ms.map(p => '<th>' + (p.endsWith('-01') || p === ms[0] ? '<small>' + p.slice(2, 4) + '년</small>' : '') + (+p.slice(5)) + '월</th>').join('') + '</tr></thead><tbody>' +
    order.map(s => '<tr class="' + s.k + '"><th>' + esc(s.a) + '</th><td class="b">' + esc(s.b) + '</td>' + ms.map((p, i) => {
      const v = mnOvVal(s, p); return mnOvCell(v, i === 11 ? 'last' : '', mnOvName(s) + ' · ' + p + (v === null ? ' · 미발표' : ''), i === 11);
    }).join('') + '</tr>').join('') + '</tbody></table></div>' +
    ss.filter(s => s.r && s.u && s.m.some(r => r[1] != null)).map(s => '<div class="mnovc">' + esc(s.a) + ' 월매출</div><div class="mnmodalchart">' + mnChart(s.m.map(r => [r[0], r[1], r[2], 0]), s.u) + '</div>').join('') +
    (doc ? '<div class="finlegend"><a class="mpdf" href="' + esc(doc) + '" target="_blank" rel="noopener">해외 매출 원문 ↗</a></div>' : '') + '</div>';
}

function mnCapShort(b) {
  if (!b) return '—';
  const won = b * 1e9 * D.usdKrw;
  return won >= 1e12 ? (won / 1e12).toFixed(won >= 1e14 ? 0 : 1) + '조원'
                     : Math.round(won / 1e8).toLocaleString() + '억원';
}

function mnCompanyRows() {
  const byCode = new Map();
  for (const m of MN) {
    let x = byCode.get(m[2]);
    if (!x) byCode.set(m[2], x = {
      code:m[2], ko:m[3], orig:m[4], cap:m[9] || 0, sect:m[10] || '기타', rows:[]
    });
    x.rows.push(m);
    if ((m[9] || 0) > x.cap) x.cap = m[9];
    if (!x.sect && m[10]) x.sect = m[10];
  }
  for (const x of byCode.values()) x.rows.sort((a,b) => a[0].localeCompare(b[0]));
  return byCode;
}

function mnLatestNumber(code) {
  const n = MNUM[code];
  if (!n || !n.m || !n.m.length) return null;
  return n.m[n.m.length - 1];
}

function mnDisplayValue(code, targetPeriod) {
  const n = MNUM[code], r = mnLatestNumber(code);
  if (!n || !r) return null;

  const exact = r[0] === targetPeriod && n.verified;
  const trustedOld = r[0] !== targetPeriod && n.historyVerified;
  if (!exact && !trustedOld) return null;

  const s = n.latest && n.latest.period === r[0] ? n.latest : null;
  let val = null, cls = '', lab = '';

  const pct = v => {
    if (v == null) return null;
    const d = v - 100;
    const n = Math.round(d);
    return {txt:(n >= 0 ? '+' : '') + n + '%',
            cls:n >= 0 ? 'up' : 'dn'};
  };
  if (s && s.same != null) {
    const p = pct(s.same); val = p.txt; cls = p.cls; lab = ' 기존점';
  } else if (s && s.all != null) {
    const p = pct(s.all); val = p.txt; cls = p.cls; lab = ' 전점';
  } else if (r[2] != null) {
    const p = pct(r[2]); val = p.txt; cls = p.cls;
    lab = n.base ? ' ' + n.base : '';
  } else if (r[1] != null) {
    val = mnFmtJPY(r[1]); lab = ' 매출';
  }
  if (!val) return null;
  return {html:'<span class="myoy ' + cls + '">' + esc(val) +
               '<small>' + esc(lab) + (trustedOld ? ' · ' + r[0].slice(5) + '월' : '') +
               '</small></span>',
          period:r[0], exact:exact};
}

function mnYoyHtml(code, targetPeriod) {
  const d = mnDisplayValue(code, targetPeriod);
  if (d) return d.html;
  const n = MNUM[code];
  return '<span class="myoy none">' + (n ? '검증중' : '수치 없음') + '</span>';
}

let mnView = 'compare';
let mnNewsOpen = false;
let mnHotOpen = false, mnHotTab = 'all';
let mnMonthSort = null;
let mnCompareScroll = null;
function mnSortCompanies(list, sort) {
  const value = x => sort === 'month' && mnMonthSort ? mnHeatValue(x.series.get(mnMonthSort.period)) : x.cap || null;
  return list.sort((a,b) => {
    let order = 0;
    if (sort === 'name') order = a.ko.localeCompare(b.ko, 'ko');
    else if (sort === 'coverage') order = b.coverage - a.coverage;
    else {
      const av = value(a), bv = value(b);
      if (av === null || bv === null) order = av === bv ? 0 : av === null ? 1 : -1;
      else order = (av - bv) * (sort === 'cap-asc' || (sort === 'month' && mnMonthSort.direction === 'asc') ? 1 : -1);
    }
    return order || b.cap - a.cap || a.code.localeCompare(b.code);
  });
}
function mnHeaderSort(key) {
  const select = document.getElementById('mnSort');
  if (key === 'cap') { select.value = select.value === 'cap' ? 'cap-asc' : 'cap'; }
  else if (key === 'name') { select.value = 'name'; }
  else {
    mnMonthSort = {period:key, direction:select.value === 'month' && mnMonthSort && mnMonthSort.period === key && mnMonthSort.direction === 'desc' ? 'asc' : 'desc'};
    const option = select.querySelector('option[value="month"]');
    option.disabled = false;
    option.textContent = key + (mnMonthSort.direction === 'desc' ? ' 큰 순' : ' 작은 순');
    select.value = 'month';
  }
  renderMonthly();
}
/* 표 위 단추 — 시총 큰 순 · 이번 달 많이 는 순 · 많이 준 순 */
function mnQuickSort(q) {
  const select = document.getElementById('mnSort');
  if (q === 'cap') select.value = 'cap';
  else {
    mnMonthSort = {period:mnPeriod(MN_B), direction:q === 'up' ? 'desc' : 'asc'};
    const option = select.querySelector('option[value="month"]');
    option.disabled = false;
    option.textContent = mnMonthSort.period + (q === 'up' ? ' 큰 순' : ' 작은 순');
    select.value = 'month';
  }
  mnCompareScroll = {left:0, top:0};
  const board = document.querySelector('#mnList .mnboard');
  if (board) board.scrollTop = 0;
  renderMonthly();
}
function mnSortAria(key, sort) {
  if (key === 'name') return sort === 'name' ? 'ascending' : 'none';
  if (key === 'cap') return sort === 'cap' ? 'descending' : sort === 'cap-asc' ? 'ascending' : 'none';
  return sort === 'month' && mnMonthSort && mnMonthSort.period === key ? (mnMonthSort.direction === 'asc' ? 'ascending' : 'descending') : 'none';
}
function mnWon(b) {                        // 176조 · 8.2조 · 8,424억
  if (!b) return '—';
  const jo = b * D.usdKrw / 1000;
  return jo >= 10 ? Math.round(jo) + '조' : jo >= 1 ? jo.toFixed(1) + '조' : Math.round(jo * 10000).toLocaleString() + '억';
}

function mnPeriod(k) { return Math.floor(k / 12) + '-' + String(k % 12 + 1).padStart(2, '0'); }
function mnHeatRows(code) {
  const num = MNUM[code];
  // 기존 파이프라인이 검증한 동일 기준의 history만 비교한다.
  return new Map(num && num.historyVerified ? (num.m || []).map(r => [r[0], r]) : []);
}
function mnHeatValue(row) { return row && Number.isFinite(row[2]) ? row[2] - 100 : null; }
function mnHeatReason(code, period) {
  const n = MNUM[code];
  if (!n) return '수치 미수집';
  if (!n.historyVerified) return '자동 추출 수치 검증 대기';
  const row = (n.m || []).find(r => r[0] === period);
  return row && row[1] != null ? '매출액은 있으나 전년동월비 미수집' : '이 달의 전년동월비 미수집';
}
/* 🔥 달리는 회사(회원님 11/29) — 최근 3개월 YoY 가 모두 +15% 이상(지속)이거나,
   최근 3개월 평균이 +5% 이상이면서 그 앞 3개월 평균보다 5%p 넘게 높고 최신 달이 플러스(가속) —
   마이너스에서 겨우 0 이 된 회사(오쇼푸드 -6→0)까지 '가속'에 들던 것을 뺐다.
   최신 달이 최근 3개월 안이고 6개월이 끊김 없이 있는 회사만 — 오래된 숫자로 달린다고 하지 않는다. 시총 큰 순. */
const HOT_KEEP = 15, HOT_ACC = 5, HOT_ACC_MIN = 5;
function mnHot(list, months) {
  const hits = [];
  for (const x of list) {
    const ks = [...x.series.keys()].filter(p => mnHeatValue(x.series.get(p)) !== null).sort();
    if (ks.length < 3) continue;
    const last = ks[ks.length - 1];
    if (last < months[months.length - 3]) continue;               // 최근 석 달 안에 낸 회사만
    const L = MN_KEY(last), seq = [];
    for (let k = L - 5; k <= L; k++) seq.push(mnHeatValue(x.series.get(mnPeriod(k))));
    const l3 = seq.slice(3), p3 = seq.slice(0, 3);
    if (l3.some(v => v === null)) continue;
    const avg = a => a.reduce((n, v) => n + v, 0) / a.length;
    const keep = l3.every(v => v >= HOT_KEEP);
    const acc = !p3.some(v => v === null) && avg(l3) >= HOT_ACC_MIN && avg(l3) - avg(p3) >= HOT_ACC && l3[2] > 0;
    if (keep || acc) hits.push({ x, seq, keep, acc, L });
  }
  if (!hits.length) return '';
  hits.sort((a, b) => b.x.cap - a.x.cap);
  const fmt = v => (Math.round(v) > 0 ? '+' : '') + (Math.round(v) || 0);
  // 최근 12개월 막대 — 막대마다 숫자, 마지막 달만 진하게(12/24 「카드」 판). 옛 6개월 줄 표는 막대가 너무 작았다.
  const chart = h => {
    const W = 520, H = 150, cw = W / 12, v = [];
    for (let k = h.L - 11; k <= h.L; k++) v.push(mnHeatValue(h.x.series.get(mnPeriod(k))));
    const pos = Math.max(0, ...v.map(a => a || 0)), neg = Math.min(0, ...v.map(a => a || 0));
    const T = 20, B = 26 + (neg < 0 ? 18 : 0), sc = (H - T - B) / Math.max(12, pos - neg), z = H - B + neg * sc;
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true">' + v.map((a, i) => {
      const cx = (cw * i + cw / 2).toFixed(1), on = i === 11;
      const mo = '<text x="' + cx + '" y="' + (H - 4) + '" text-anchor="middle" font-size="14.5" font-weight="' + (on ? 800 : 500) +
        '" fill="' + (on ? '#FFB020' : '#93a4b1') + '">' + ((h.L - 11 + i) % 12 + 1) + '월</text>';
      if (a === null) return mo;
      const q = Math.max(2, Math.abs(a) * sc), t = fmt(a);
      return mo + '<rect x="' + (cx - 14).toFixed(1) + '" y="' + (a >= 0 ? z - q : z).toFixed(1) + '" width="28" height="' + q.toFixed(1) +
        '" fill="' + (a >= 0 ? '#F0435A' : '#7FD1A4') + '" opacity="' + (on ? 1 : .55) + '"/>' +
        '<text x="' + cx + '" y="' + (a >= 0 ? z - q - 6 : z + q + 16).toFixed(1) + '" text-anchor="middle" font-size="' + (t.length > 3 ? 14.5 : 17) +
        '" font-weight="800" fill="' + (on ? '#fff' : a >= 0 ? '#ff8a98' : '#7FD1A4') + '">' + t + '</text>';
    }).join('') + '<line x1="0" x2="' + W + '" y1="' + z.toFixed(1) + '" y2="' + z.toFixed(1) + '" stroke="#3a4a57"/></svg>';
  };
  const tab = { all:hits, keep:hits.filter(h => h.keep), acc:hits.filter(h => !h.keep) };
  const cur = tab[mnHotTab] || hits, shown = mnHotOpen ? cur : cur.slice(0, 9);
  const btn = (k, t, tip) => '<button type="button" data-mnhot="' + k + '" title="' + tip + '"' + (mnHotTab === k ? ' class="on"' : '') + '>' + t + ' ' + tab[k].length + '</button>';
  return '<div class="mvh"><b>잘 나가는 회사</b><span>' + hits.length + '곳 · 전년동월비 % · 최근 12개월</span><div class="mvt">' +
    btn('all', '전체', '강세 지속과 가속') +
    btn('keep', '강세 지속', '3개월 연속 +' + HOT_KEEP + '% 이상') +
    btn('acc', '가속', '최근 3개월 평균 +' + HOT_ACC_MIN + '% 이상이고 직전 3개월보다 ' + HOT_ACC + '%p 넘게 높음') + '</div></div>' +
    '<div class="mvc">' + shown.map(h => {
      const last = h.seq[5];
      return '<button type="button" class="mvk" data-mcode="' + esc(h.x.code) + '"><span class="t"><span><span class="n">' + esc(h.x.ko) +
        '</span><span class="c"><em>' + esc(h.x.code) + '</em> · ' + mnWon(h.x.cap) + ' · ' + (h.keep ? '강세 지속' : '가속') + '</span></span>' +
        '<span class="v' + (last < 0 ? ' dn' : '') + '">' + (h.L < MN_B ? '<small>' + (h.L % 12 + 1) + '월</small>' : '') + fmt(last) + '%</span></span>' + chart(h) + '</button>';
    }).join('') + '</div>' +
    (cur.length > 9 ? '<button type="button" class="mvmore" data-mnhotmore>' + (mnHotOpen ? '접기' : (cur.length - 9) + '곳 더보기') + '</button>' : '');
}
/* 회사별 5년 흐름 — 카드 하나가 막대 60개. 눈금은 회사마다 다르다(가는 선에 %를 적는다) — 같은 눈금이면 세븐앤아이처럼 큰 회사가 납작해진다. 튀는 달은 끝에서 자른다. */
let mnForm = 'chart', mnY5Open = false;
const mnR = v => (Math.round(v) > 0 ? '+' : '') + (Math.round(v) || 0) + '%';
const mnYm = k => Math.floor(k / 12) + '년 ' + (k % 12 + 1) + '월';
function mnY5Svg(series, ph) {
  const W = 360, H = ph ? 112 : 124, bw = (W - 42) / 60, top = 4, bot = H - 24, vs = [];
  for (let i = 0; i < 60; i++) { const a = mnHeatValue(series.get(mnPeriod(MN_B - 59 + i))); if (a !== null) vs.push(a); }
  vs.sort((a, b) => a - b);
  const at = q => vs.length ? vs[Math.round((vs.length - 1) * q)] : 0, hi = Math.max(6, at(.96) * 1.12), lo = Math.min(-hi * .12, at(.04) * 1.12);
  const Y = v => top + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (bot - top), z = Y(0), gl = [100, 50, 20, 10, 5].find(g => g <= hi * .9) || 5;
  const d = ['', '', ''];
  let ax = '<path d="M0 ' + Y(gl).toFixed(1) + 'H' + (W - 40) + '" stroke="#34424e"/><text x="' + W + '" y="' + (Y(gl) + 5).toFixed(1) + '" text-anchor="end" font-size="' + (gl > 99 ? 12 : 14) + '" font-weight="600" fill="#93a4b1">+' + gl + '%</text>';
  for (let i = 0; i < 60; i++) {
    const k = MN_B - 59 + i, x = i * bw, v = mnHeatValue(series.get(mnPeriod(k)));
    if (k % 12 === 0) ax += '<path d="M' + x.toFixed(1) + ' ' + top + 'V' + bot + '" stroke="#2b3742"/><text x="' + (x + 6 * bw).toFixed(1) + '" y="' + (H - 5) + '" text-anchor="middle" font-size="15" font-weight="600" fill="#93a4b1">' + (i > 54 ? '' : Math.floor(k / 12)) + '</text>';
    if (v === null) continue;
    const y = Y(v), q = Math.max(1.5, Math.abs(y - z));
    d[i === 59 ? 2 : v >= 0 ? 0 : 1] += 'M' + (x + .6).toFixed(1) + ' ' + (v >= 0 ? z - q : z).toFixed(1) + 'h' + (bw - 1.2).toFixed(1) + 'v' + q.toFixed(1) + 'h-' + (bw - 1.2).toFixed(1) + 'z';
  }
  return '<svg viewBox="0 0 ' + W + ' ' + H + '" data-mny5 aria-hidden="true">' + ax + '<path d="' + d[0] + '" fill="#C93B50"/><path d="' + d[1] + '" fill="#4FA583"/><path d="' + d[2] + '" fill="#FFB020"/>' +
    '<path d="M0 ' + z.toFixed(1) + 'H' + (W - 40) + '" stroke="#5a6b78"/></svg>';
}
function mnY5Cards(list) {
  const ph = innerWidth < 760, n = ph ? 20 : 30, shown = mnY5Open ? list : list.slice(0, n);
  return '<div class="mvc">' + shown.map(x => {
    const ks = [...x.series.keys()].filter(p => mnHeatValue(x.series.get(p)) !== null).sort(), p = ks[ks.length - 1], v = p ? mnHeatValue(x.series.get(p)) : null;
    const late = p && MN_KEY(p) < MN_B ? '<small>' + (+p.slice(5)) + '월</small>' : '';
    return '<button type="button" class="mvk y5" data-mcode="' + esc(x.code) + '"><span class="t"><span><span class="n">' + esc(x.ko) + '</span><span class="c"><em>' + esc(x.code) + '</em> · ' + mnWon(x.cap) +
      '</span></span><span class="v' + (v < 0 ? ' dn' : '') + '">' + (v === null ? '—' : late + mnR(v)) + '</span></span>' + mnY5Svg(x.series, ph) + '</button>';
  }).join('') + '</div>' + (list.length > n ? '<button type="button" class="mvmore" data-mny5more>' + (mnY5Open ? '접기' : (list.length - n) + '곳 더보기') + '</button>' : '');
}
/* 일본 업황(회원님 12/25 시안 1·8번, 2018년부터) — 매출 증가율(중간값)·매출 증가 기업 비중 + 업종 카드. 업종은 data/monthly_sector_jp.json.
   밑의 날짜 줄을 왼→오른쪽으로 끌면 그 기간, 오른→왼쪽은 바로 전 기간, 두 번 누르면 전체. */
let mnBzD = null, mnBzR = null, mnBzBack = [];
const MN_BZ0 = 2018 * 12;
// 기여도 묶음 — 업종 12개를 그대로 쌓으면 색이 너무 많다. 마우스를 올리면 12개를 다 보여 준다.
const MN_BZG = [['외식', '#E0702F', ['외식']], ['의류·백화점', '#3987E5', ['의류·잡화', '백화점']], ['슈퍼·드럭스토어·할인점', '#2BAA7C', ['슈퍼·편의점', '드럭스토어', '할인·생활용품']],
  ['IT·기업 간 거래', '#9A73E0', ['IT·소프트웨어', '기업 간 거래']], ['그 외', '#7E8C98', []]];
function mnBzCalc(all) {
  const N = MN_B - MN_BZ0 + 1, by = {}, mem = {}, S = D.monSect || {}, tot = Array.from({length:N}, () => [0, 0]), al = Array.from({length:N}, () => []), cos = new Set();
  for (const x of all) {
    const t = S[x.code];
    if (!t) continue;
    const o = by[t] = by[t] || Array.from({length:N}, () => []);
    let has = false;
    for (let i = 0; i < N; i++) {
      const v = mnHeatValue(x.series.get(mnPeriod(MN_BZ0 + i)));
      if (v !== null) has = true;
      if (v === null) continue;
      o[i].push(v); al[i].push(v); tot[i][1]++; if (v > 0) tot[i][0]++; cos.add(x.code);
    }
    if (has) (mem[t] = mem[t] || []).push(x);
  }
  const ma = a => a.map((_, i) => { const z = a.slice(Math.max(0, i - 2), i + 1); return z.length < 3 || z.includes(null) ? null : (z[0] + z[1] + z[2]) / 3; });
  const med = v => { if (v.length < 3) return null; v.sort((a, b) => a - b); const h = v.length >> 1; return v.length % 2 ? v[h] : (v[h - 1] + v[h]) / 2; };
  const sec = Object.keys(by).filter(t => t !== '기타').map(t => { const m = by[t].map(med), l = ma(m), p = l.filter(v => v !== null).pop(); return {t, m, cs:mem[t].sort((a, b) => (b.cap || 0) - (a.cap || 0)), n:by[t].map(v => v.length), last:p === undefined ? null : p}; })
    .filter(o => o.last !== null).sort((a, b) => b.last - a.last);
  // 기여도(%p) = 그 업종 회사들의 증가율 합 ÷ 전체 회사 수. 다 더하면 전체 평균. 한 회사가 흔들지 않게 ±50% 에서 자른다.
  const ct = Object.keys(by).map(t => ({t, m:ma(by[t].map((v, i) => al[i].length < 30 ? null : v.reduce((q, z) => q + Math.max(-50, Math.min(50, z)), 0) / al[i].length))}));
  const cg = MN_BZG.map(g => { const z = ct.filter(o => g[2].length ? g[2].includes(o.t) : !MN_BZG.some(h => h[2].includes(o.t))); return al.map((_, i) => z.length && z[0].m[i] !== null ? z.reduce((q, o) => q + o.m[i], 0) : null); });
  const gm = al.map(v => v.length < 30 ? null : med(v));
  return {N, tot, ct, cg, gm, gr:ma(gm), up:ma(tot.map(q => q[1] < 30 ? null : q[0] / q[1] * 100)), sec, cos:cos.size};
}
function mnBz(all) {
  const d = mnBzD = mnBzCalc(all), ph = Math.min(innerWidth, screen.width) < 760, [a, b] = mnBzR || [0, d.N - 1], n = b - a + 1;
  const W = ph ? 760 : 1180, H = ph ? 480 : 430, x0 = 58, cw = (W - x0 - 6) / n, bot = H - (ph ? 36 : 54);
  const X = i => x0 + cw * (i - a + .5);
  Object.assign(d, {a, n, x0, cw, W, H, bot});
  const big = (U, id, label) => {                          // 꺾은선 하나 — id '' = 비중(0~100%), 'g' = 증가율
  const vs = U.slice(a, b + 1).filter(v => v !== null), gr = id === 'g', st = gr ? 10 : 20;
  const lo = gr ? Math.floor((Math.min(...vs, 0) - 1.5) / 10) * 10 : Math.max(0, Math.floor((Math.min(...vs, 60) - 5) / 10) * 10), hi = gr ? Math.ceil((Math.max(...vs, 5) + 2) / 5) * 5 : 100;
  const Y = v => 14 + (hi - v) / (hi - lo) * (bot - 14);
  let g = '', ln = '', on = false, tx = '', dots = '';
  for (let t = Math.ceil(lo / st) * st; t <= hi; t += st) g += '<path d="M' + x0 + ' ' + Y(t) + 'H' + W + '" stroke="' + (t === (gr ? 0 : 50) ? '#6a7b88' : '#26323c') + '"/><text x="' + (x0 - 8) + '" y="' + (Y(t) + 6) + '" text-anchor="end" font-size="' + (ph ? 20 : 17) + '" font-weight="700" fill="#c9d4dc">' + t + '%</text>';
  for (let i = a; i <= b; i++) {
    const k = MN_BZ0 + i, mo = k % 12 + 1;
    if (mo === 1 || i === a) {
      const w = Math.min(12 - mo + 1, b - i + 1) * cw;
      if (i > a) g += '<path d="M' + (X(i) - cw / 2).toFixed(1) + ' 14V' + (H - 4) + '" stroke="#2f3d49"/>';
      if (w > 50) g += '<text x="' + (X(i) - cw / 2 + w / 2).toFixed(1) + '" y="' + (H - 6) + '" text-anchor="middle" font-size="' + (ph ? 22 : 18) + '" font-weight="800" fill="#fff">' + Math.floor(k / 12) + '</text>';
    }
    if (!ph && (cw >= 15 || mo % 3 === 0)) g += '<text x="' + X(i).toFixed(1) + '" y="' + (bot + 20) + '" text-anchor="middle" font-size="13" font-weight="700" fill="#c9d4dc">' + mo + '</text>';
    const v = U[i];
    if (v === null) { on = false; continue; }
    ln += (on ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(v).toFixed(1); on = true;
    if (!ph) dots += '<circle cx="' + X(i).toFixed(1) + '" cy="' + Y(v).toFixed(1) + '" r="2.8" fill="#FFB020"/>';
  }
  // 숫자 — 끝 · 꺾이는 곳 · 나머지 순으로 놓고, 자리가 겹치면 반대쪽, 그래도 겹치면 뺀다
  const box = [], F = ph ? 21 : cw >= 18 ? 16 : 14, ext = i => { const v = U[i], z = U.slice(Math.max(a, i - 4), Math.min(b, i + 4) + 1).filter(x => x !== null); return v === Math.max(...z) || v === Math.min(...z); };
  const seq = Array.from({length:n}, (_, j) => a + j).filter(i => U[i] !== null), lastI = seq[seq.length - 1];
  for (const i of [lastI, ...seq.filter(i => i !== lastI && ext(i)), ...seq.filter(i => i !== lastI && !ext(i))]) {
    const v = U[i], p = U[i - 1], q = U[i + 1], up = p == null || q == null || v >= (p + q) / 2, f = i === lastI ? F * 1.35 : F, t = String(Math.round(v)), w = t.length * f * .58 + 4;
    const x = Math.min(X(i), W - w / 2);
    for (const side of up ? [1, 0] : [0, 1]) {
      const y = Y(v) + (side ? -9 : f + 5), r = [x - w / 2, y - f * .8, x + w / 2, y + 2];
      if (box.some(o => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1])) continue;
      if (i !== lastI && seq.some(j => j !== i && X(j) > r[0] && X(j) < r[2] && Y(U[j]) > r[1] && Y(U[j]) < r[3])) continue;
      box.push(r);
      tx += '<text x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" text-anchor="middle" font-size="' + f.toFixed(1) + '" font-weight="800" fill="' + (i === lastI ? '#fff' : '#FFB020') + '" paint-order="stroke" stroke="#0f1419" stroke-width="4">' + t + '</text>';
      break;
    }
  }
  return '<div class="mvtemp"><svg viewBox="0 0 ' + W + ' ' + H + '" data-mnbz="' + id + '" role="img" aria-label="' + label + '">' + g + '<rect data-sel y="14" height="' + (H - 14) + '" width="0" fill="#FFB020" opacity=".18"/><path d="' + ln + '" fill="none" stroke="#FFB020" stroke-width="' + (ph ? 4 : 3.4) + '" stroke-linejoin="round"/>' + dots + tx +
    '<path data-x d="" stroke="#c9d4dc" stroke-width="1.5"/><rect data-ax x="' + x0 + '" y="' + bot + '" width="' + (W - x0) + '" height="' + (H - bot) + '" fill="transparent" style="cursor:ew-resize;touch-action:none"/></svg></div>';
  };
  const stack = () => {                                    // 업종별 기여도 — 0 위아래로 쌓은 막대
    const sum = sg => d.cg.reduce((q, m) => Array.from({length:n}, (_, j) => q[j] + Math.max(0, sg * (m[a + j] || 0))), Array(n).fill(0));
    const hi = Math.ceil((Math.max(...sum(1), 4) + .5) / 5) * 5, lo = -Math.ceil((Math.max(...sum(-1)) + .5) / 5) * 5, Y = v => 14 + (hi - v) / (hi - lo) * (bot - 14), gap = Math.min(1.5, cw * .12);
    let g = '', bars = MN_BZG.map(() => '');
    for (let t = Math.ceil(lo / 10) * 10; t <= hi; t += 10) g += '<path d="M' + x0 + ' ' + Y(t) + 'H' + W + '" stroke="#26323c"/><text x="' + (x0 - 8) + '" y="' + (Y(t) + 6) + '" text-anchor="end" font-size="' + (ph ? 20 : 17) + '" font-weight="700" fill="#c9d4dc">' + t + '</text>';
    for (let i = a; i <= b; i++) {
      const k = MN_BZ0 + i, mo = k % 12 + 1, x = X(i) - cw / 2;
      if (mo === 1 || i === a) {
        const w = Math.min(12 - mo + 1, b - i + 1) * cw;
        if (i > a) g += '<path d="M' + x.toFixed(1) + ' 14V' + (H - 4) + '" stroke="#2f3d49"/>';
        if (w > 50) g += '<text x="' + (x + w / 2).toFixed(1) + '" y="' + (H - 6) + '" text-anchor="middle" font-size="' + (ph ? 22 : 18) + '" font-weight="800" fill="#fff">' + Math.floor(k / 12) + '</text>';
      }
      if (!ph && (cw >= 15 || mo % 3 === 0)) g += '<text x="' + X(i).toFixed(1) + '" y="' + (bot + 20) + '" text-anchor="middle" font-size="13" font-weight="700" fill="#c9d4dc">' + mo + '</text>';
      let p = 0, q = 0;
      d.cg.forEach((m, j) => {
        const v = m[i];
        if (!v) return;
        const y1 = v > 0 ? Y(p + v) : Y(q), y2 = v > 0 ? Y(p) : Y(q + v);
        if (v > 0) p += v; else q += v;
        bars[j] += 'M' + (x + gap).toFixed(2) + ' ' + y1.toFixed(1) + 'h' + (cw - 2 * gap).toFixed(2) + 'V' + y2.toFixed(1) + 'h-' + (cw - 2 * gap).toFixed(2) + 'z';
      });
    }
    return '<div class="bzl"' + (ph ? ' style="font-size:30px"' : '') + '>' + MN_BZG.map(q => '<span><i style="background:' + q[1] + '"></i>' + q[0] + '</span>').join('') + '</div><div class="mvtemp"><svg viewBox="0 0 ' + W + ' ' + H + '" data-mnbz="c" role="img" aria-label="업종별로 전체 매출 증가율에 보탠 몫">' + g +
      '<rect data-sel y="14" height="' + (H - 14) + '" width="0" fill="#FFB020" opacity=".18"/>' + bars.map((p, j) => '<path d="' + p + '" fill="' + MN_BZG[j][1] + '"/>').join('') + '<path d="M' + x0 + ' ' + Y(0).toFixed(1) + 'H' + W + '" stroke="#93a4b1" stroke-width="1.5"/>' +
      '<path data-x d="" stroke="#c9d4dc" stroke-width="1.5"/><rect data-ax x="' + x0 + '" y="' + bot + '" width="' + (W - x0) + '" height="' + (H - bot) + '" fill="transparent" style="cursor:ew-resize;touch-action:none"/></svg></div>';
  };
  const card = (o, z) => {
    const w = 360, h = 128, bw = w / n, t = 6, bt = h - 24, q = o.m.slice(a, b + 1).filter(v => v !== null).sort((x, y) => x - y);
    const at = f => q.length ? q[Math.round((q.length - 1) * f)] : 0, top = Math.max(8, at(.96) * 1.1), low = Math.max(-top * 1.6, Math.min(-top * .12, at(.04) * 1.1));
    const y = v => t + (top - Math.max(low, Math.min(top, v))) / (top - low) * (bt - t), y0 = y(0), dd = ['', '', ''];
    let ax = '';
    for (let i = a; i <= b; i++) {
      const k = MN_BZ0 + i, x = (i - a) * bw, v = o.m[i];
      if (k % 12 === 0 || i === a) {
        const ww = Math.min(12 - k % 12, b - i + 1) * bw;
        if (i > a) ax += '<path d="M' + x.toFixed(1) + ' ' + t + 'V' + bt + '" stroke="#2b3742"/>';
        if (ww > 28) ax += '<text x="' + (x + ww / 2).toFixed(1) + '" y="' + (h - 5) + '" text-anchor="middle" font-size="' + (ph ? 16 : 14) + '" font-weight="600" fill="#93a4b1">' + String(Math.floor(k / 12)).slice(2) + (ph ? '' : '년') + '</text>';
      }
      if (v === null) continue;
      const c = Math.max(1.5, Math.abs(y(v) - y0)), gap = Math.min(.6, bw * .12);
      dd[i === d.N - 1 ? 2 : v >= 0 ? 0 : 1] += 'M' + (x + gap).toFixed(2) + ' ' + (v >= 0 ? y0 - c : y0).toFixed(1) + 'h' + (bw - 2 * gap).toFixed(2) + 'v' + c.toFixed(1) + 'h-' + (bw - 2 * gap).toFixed(2) + 'z';
    }
    return '<div class="mvk y5 bz" data-mnsec="' + z + '"><span class="t"><span class="n">' + esc(o.t) + '</span><span class="v' + (Math.round(o.last) < 0 ? ' dn' : '') + '"' + (Math.round(o.last) ? '' : ' style="color:#fff"') + '>' + mnR(o.last) + '</span></span><svg viewBox="0 0 ' + w + ' ' + h + '" data-mnbz="' + z + '" aria-hidden="true">' + ax +
      '<path d="' + dd[0] + '" fill="#C93B50"/><path d="' + dd[1] + '" fill="#4FA583"/><path d="' + dd[2] + '" fill="#FFB020"/><path d="M0 ' + y0.toFixed(1) + 'H' + w + '" stroke="#5a6b78"/></svg></div>';
  };
  return '<div class="mvh"><b>일본 업황</b><span>월매출 내는 회사 ' + d.cos + '곳</span></div>' +
    '<div class="mvs">매출 증가율 <small>(전년동월비 중간값, 3개월 평균, %)</small></div>' + big(d.gr, 'g', '달마다 회사들의 매출 증가율 중간값') +
    '<div class="mvs">업종별 기여도 <small>(전체 평균 증가율에 보탠 몫, 3개월 평균, %p)</small></div>' + stack() +
    '<div class="mvs">매출 증가 기업 비중 <small>(3개월 평균, %)</small></div>' + big(d.up, '', '달마다 매출이 1년 전보다 증가한 기업의 비중') +
    '<div class="mvs">업종별 매출 증가율 <small>(막대 = 전년동월비, 숫자 = 최근 3개월 평균, %)</small></div><div class="mvc">' + d.sec.map(card).join('') + '</div>';
}
(() => {                                                  // 날짜 줄 끌기
  let s = null, i0 = 0, i1 = 0;
  const at = e => { const b = s.getBoundingClientRect(), d = mnBzD; return d.a + Math.max(0, Math.min(d.n - 1, Math.floor(((e.clientX - b.left) / b.width * d.W - d.x0) / d.cw))); };
  const set = r => { mnBzR = r && r[0] === 0 && r[1] === mnBzD.N - 1 ? null : r; renderMonthly(); };
  addEventListener('pointerdown', e => { const q = e.target.closest && e.target.closest('[data-ax]'); if (!q) return; s = q.closest('svg'); i0 = i1 = at(e); e.preventDefault(); });
  addEventListener('pointermove', e => {
    if (!s) return;
    i1 = at(e);
    const d = mnBzD, a = Math.min(i0, i1), b = Math.max(i0, i1), r = s.querySelector('[data-sel]');
    r.setAttribute('x', d.x0 + (a - d.a) * d.cw); r.setAttribute('width', i1 > i0 ? (b - a + 1) * d.cw : 0);
  });
  addEventListener('pointerup', () => {
    if (!s) return;
    s = null;
    if (i1 - i0 >= 5) { mnBzBack.push(mnBzR); set([i0, i1]); }
    else if (i0 - i1 >= 3) set(mnBzBack.length ? mnBzBack.pop() : null);
    else document.querySelectorAll('[data-mnbz] [data-sel]').forEach(r => r.setAttribute('width', 0));
  });
  addEventListener('dblclick', e => { if (e.target.closest && e.target.closest('[data-ax]')) { mnBzBack = []; set(null); } });
})();
function mnTipMove(e) {
  let tip = document.getElementById('mnTip');
  const kc = e.target.closest && e.target.closest('[data-mnsec]');     // 업종 카드는 제목 위에서도 뜬다
  const s = kc ? kc.querySelector('svg') : e.target.closest && e.target.closest('svg[data-mny5],svg[data-mnbz]');
  document.querySelectorAll('svg[data-mnbz] [data-x]').forEach(q => { if (!s || !s.contains(q)) q.setAttribute('d', ''); });
  if (!s) { if (tip) tip.style.display = 'none'; return; }
  if (!tip) { tip = document.createElement('div'); tip.id = 'mnTip'; if (screen.width < 760 && innerWidth > 1000) tip.className = 'ph'; document.body.appendChild(tip); }
  const b = s.getBoundingClientRect(), f = (e.clientX - b.left) / b.width;
  if (s.hasAttribute('data-mny5')) {
    const i = Math.max(0, Math.min(59, Math.floor(f * 360 / 318 * 60))), k = MN_B - 59 + i, c = s.closest('[data-mcode]').dataset.mcode, id = s.dataset.mny5,
      v = mnHeatValue((id ? mnOvMap(mnOv(c).find(o => o.id === id)) : mnHeatRows(c)).get(mnPeriod(k)));
    tip.innerHTML = '<span>' + mnYm(k) + '</span>' + (v === null ? '자료 없음' : mnR(v));
  } else {
    const d = mnBzD, z = s.dataset.mnbz, big = z === '' || z === 'g' || z === 'c', i = d.a + Math.max(0, Math.min(d.n - 1, Math.floor(big ? (f * d.W - d.x0) / d.cw : f * d.n))), ym = '<span>' + mnYm(MN_BZ0 + i) + '</span>';
    if (big) {
      const x = d.x0 + d.cw * (i - d.a + .5), v = z ? d.gr[i] : d.up[i], q = d.tot[i];
      s.querySelector('[data-x]').setAttribute('d', 'M' + x + ' 14V' + d.bot);
      if (z === 'c') {
        const w = d.ct.filter(o => o.m[i] !== null).sort((p, q) => q.m[i] - p.m[i]), pv = v => { const u = Math.round(v * 10) / 10; return (u > 0 ? '+' : u < 0 ? '-' : '') + Math.abs(u).toFixed(1); };
        tip.innerHTML = '<div class="bzt"><b>' + mnYm(MN_BZ0 + i) + '</b><div class="m">전체 평균 <b>' + (w.length ? pv(w.reduce((q, o) => q + o.m[i], 0)) + '%' : '–') + '</b></div>' + w.map(o => { const u = Math.round(o.m[i] * 10) / 10; return '<div class="r"><i>' + esc(o.t) + '</i><b class="' + (u < 0 ? 'dn' : u > 0 ? 'up' : '') + '">' + pv(o.m[i]) + '%p</b></div>'; }).join('') + '</div>';
      } else tip.innerHTML = ym + (v === null ? '자료 없음' : z ? mnR(v) + '<br><span>그 달</span>' + mnR(d.gm[i]) + ' <span>(' + q[1] + '곳)</span>' : Math.round(v) + '%<br><span>그 달</span>' + q[1] + '곳 중 ' + q[0] + '곳');
    } else {                                              // 업종 — 회사 수, 그 달 중간값, 시가총액 큰 순 대표 회사
      const o = d.sec[+z], k = e.clientY < b.top ? d.a + d.n - 1 : Math.max(d.a, Math.min(d.a + d.n - 1, i)), top = o.cs.slice(0, 8);
      tip.innerHTML = '<div class="bzt"><b>' + esc(o.t) + '</b> ' + o.cs.length + '곳<div class="m">' + mnYm(MN_BZ0 + k) + ' 중간값 <b>' + (o.m[k] === null ? '–' : mnR(o.m[k])) + '</b></div>' +
        top.map(x => { const v = mnHeatValue(x.series.get(mnPeriod(MN_BZ0 + k))); return '<div class="r"><i>' + esc(x.ko) + '</i><b class="' + (v === null ? '' : v < 0 ? 'dn' : 'up') + '">' + (v === null ? '–' : mnR(v)) + '</b></div>'; }).join('') +
        (o.cs.length > top.length ? '<div class="m">외 ' + (o.cs.length - top.length) + '곳</div>' : '') + '</div>';
    }
  }
  tip.style.display = 'block';
  const t = tip.getBoundingClientRect();
  tip.style.left = Math.max(6, Math.min(innerWidth - t.width - 6, e.clientX + 16)) + 'px';
  tip.style.top = Math.max(4, Math.min(innerHeight - t.height - 4, e.clientY - t.height - 14 > 4 ? e.clientY - t.height - 14 : e.clientY + 18)) + 'px';
}
addEventListener('pointermove', mnTipMove, {passive:true});
addEventListener('pointerdown', mnTipMove, {passive:true});
addEventListener('scroll', () => { const t = document.getElementById('mnTip'); if (t) t.style.display = 'none'; }, {passive:true});

/* 최근 업데이트 알리미 — 공식 발표일이 확인된 줄만, 최신 5건. 필터와 무관하게
   '방금 누가 냈나'를 보여 준다. 발표일 모르는 줄은 순서를 못 매기므로 뺀다. */
function mnRecentNews(byCode) {
  const hits = [];
  for (const x of byCode.values()) {
    const r = x.rows.filter(m => m[0] && m[11] === 'official').pop();
    if (r) hits.push({x, day:r[0], per:r[5]});
  }
  hits.sort((a,b) => b.day.localeCompare(a.day) || b.x.cap - a.x.cap);
  if (!hits.length) return '';
  // 접힌 때 12건, 펼치면 최근 30일 전부.
  const since = iso(new Date(parse(hits[0].day).getTime() - 30 * 864e5));
  const all = hits.filter(h => h.day >= since);
  const shown = mnNewsOpen ? all : all.slice(0, 12);
  const more = all.length > 12
    ? '<button class="mnnewsmore" data-mnnews>' + (mnNewsOpen ? '접기 ▲' : '+' + (all.length - 12) + '곳 더보기 ▼') + '</button>' : '';
  return '<div class="mnnews' + (mnNewsOpen ? ' open' : '') + '" aria-label="최근 업데이트된 월매출"><b>최근 업데이트 <small>(' + all.length + '곳 · 30일)</small></b>' +
    (mnNewsOpen ? more : '') + '<div class="mnnewslist">' +
    shown.map(h => '<button data-mngo="' + esc(h.x.code) + '" title="' + esc(h.x.orig + ' · 표에서 이 회사로 이동') + '"><span class="mnnewsd">' +
      (+h.day.slice(5,7)) + '/' + (+h.day.slice(8,10)) + '</span>' + esc(h.x.ko) + ' ' + (h.per ? (+h.per.slice(5)) + '월분' : '') + '</button>').join('<span aria-hidden="true">·</span>') +
    '</div>' + (mnNewsOpen ? '' : more) + '</div>';
}

/* 알리미에서 누르면 표의 그 회사 줄로 간다. 필터에 가려져 있으면 필터를 풀고 간다. */
function mnGoTo(code) {
  const host = document.getElementById('mnList');
  const card = mnForm === 'chart';
  const find = () => { if (card) { if (!mnY5Open) { mnY5Open = true; renderMonthly(); } return host.querySelector('.mvk[data-mcode="' + CSS.escape(code) + '"]'); } if (mnMore) mnMore(1e9); return host.querySelector('.mnmatrix tr[data-mrow="' + CSS.escape(code) + '"]'); };
  let tr = mnView === 'compare' ? find() : null;
  if (!tr) {
    mnView = 'compare';
    document.querySelectorAll('[data-mnview]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.mnview === 'compare')));
    document.getElementById('mnQ').value = '';
    document.getElementById('mnCap').value = '0';
    renderMonthly();
    tr = find();
    if (!tr) { document.getElementById('mnNum').checked = false; renderMonthly(); tr = find(); }
  }
  if (!tr) { openMonthly(code); return; }
  if (card) { tr.scrollIntoView({block:'center'}); tr.classList.remove('mnflash'); void tr.offsetWidth; tr.classList.add('mnflash'); return; }
  const board = tr.closest('.mnboard'), head = board.querySelector('thead');
  board.scrollTop = tr.offsetTop - (head ? head.offsetHeight : 0);
  board.scrollIntoView({block:'start', behavior:'smooth'});
  tr.classList.remove('mnflash'); void tr.offsetWidth; tr.classList.add('mnflash');
}

let mnMore = null;                               // 월매출 표에 줄을 몇 째까지 더 넣기 — 다 넣었으면 null
/* 월매출 표는 칸이 2만 개라 통째로 두면 폰이 종목창 하나 여는 데도 다 다시 셈했다(12/24). 앞의 몇 줄만 넣고 표를 내리면 이어 넣는다.
   아직 안 넣은 줄의 자리는 빈 줄(.mnrest) 하나가 높이로 지켜서 스크롤 막대는 전과 같다. */
const MN_FIRST = 40;
function mnFill(board, rest, list, row) {
  const h = rest.previousElementSibling.offsetHeight || 46;
  let at = MN_FIRST;
  const more = to => {
    to = Math.min(list.length, to);
    if (to > at) { rest.insertAdjacentHTML('beforebegin', list.slice(at, to).map(row).join('')); at = to; }
    if (at < list.length) rest.firstChild.style.height = (list.length - at) * h + 'px';
    else { rest.remove(); if (mnMore === more) mnMore = null; }
  };
  const near = top => { const need = Math.ceil((top + board.clientHeight) / h) + 20; if (need > at) more(need + 40); };
  mnMore = more;
  more(0);
  if (mnCompareScroll) near(mnCompareScroll.top);
  board.addEventListener('scroll', () => { if (rest.isConnected) near(board.scrollTop); }, {passive:true});
}
function renderMonthly() {
  const host = document.getElementById('mnList');
  if (!host) return;
  const previousBoard = host.querySelector('.mnboard:has(.mnmatrix:not(.mnovt))');
  if (previousBoard) mnCompareScroll = {left:previousBoard.scrollLeft, top:previousBoard.scrollTop};
  const byCode = mnCompanyRows();
  const months = Array.from({length:24}, (_,i) => mnPeriod(MN_B - 23 + i));
  const capJo = b => b ? b * D.usdKrw / 1000 : 0;
  const q = document.getElementById('mnQ').value.trim().toLowerCase();
  const capMin = +document.getElementById('mnCap').value;
  const numOnly = document.getElementById('mnNum').checked;
  const list = [], list0 = [];                   // list0 = 「수치 있는 종목만」 을 타지 않는 목록(해외 보기)
  for (const x of byCode.values()) {
    x.last = x.rows[x.rows.length - 1];
    x.series = mnHeatRows(x.code);
    x.coverage = months.filter(p => mnHeatValue(x.series.get(p)) !== null).length;
    if (capMin && capJo(x.cap) < capMin) continue;
    if (q && !(x.code + ' ' + x.ko + ' ' + x.orig).toLowerCase().includes(q)) continue;
    list0.push(x);
    if (numOnly && !x.coverage) continue;
    list.push(x);
  }
  const sort = document.getElementById('mnSort').value;
  mnSortCompanies(list, sort);
  document.getElementById('mnMeta').textContent = '전년동월비 · ' + (mnView !== 'audit' && mnForm === 'chart' ? '5년' : mnView === 'ov' ? '최근 13개월' : '최근 24개월');
  document.getElementById('mnCnt').textContent = list.length + '개사';
  const top = document.getElementById('mnTop');
  if (top) {                               // 카드는 아래 검색·시총 거름을 타지 않는다 — 글자를 칠 때 화면이 들썩이지 않게
    for (const x of byCode.values()) if (!x.series) x.series = mnHeatRows(x.code);
    const t = mnRecentNews(byCode) + mnHot([...byCode.values()], months) + mnBz([...byCode.values()]);
    if (top._h !== t) { top._h = t; top.innerHTML = t; }
  }
  document.getElementById('mnSort').hidden = mnView !== 'audit';
  if (mnView === 'ov') {
    const ol = list0.filter(x => mnOv(x.code).length);
    for (const code of Object.keys(D.monthlyOv || {})) if (!byCode.has(code)) {      // 월매출 목록 밖(자동차) — 이름·시총은 실적 캘린더 줄에서
      const w = ROWS.find(r => r[9] === 'jp' && r[1] === code);
      if (w && !(capMin && capJo(w[11]) < capMin) && (!q || (code + ' ' + w[2] + ' ' + w[7]).toLowerCase().includes(q))) ol.push({code, ko: w[2], orig: w[7], cap: w[11] || 0});
    }
    document.getElementById('mnCnt').textContent = ol.length + '개사';
    const pv = host.querySelector('.mnboard:has(.mnovt)'), left = pv ? pv.scrollLeft : null;
    mnMore = null;
    host.innerHTML = mnOvBoard(ol, months);
    const b = host.querySelector('.mnboard');
    if (b) b.scrollLeft = left === null ? b.scrollWidth : left;
    return;
  }
  let html = '', row = null;
  if (!list.length) { host.innerHTML = html + '<div class="mnempty">조건에 맞는 월매출 종목이 없습니다.</div>'; return; }
  if (mnView === 'audit') {
    html += '<div class="mnboard"><table class="mnaudit"><thead><tr><th>기업</th><th>수집 개월</th><th>비교 기준</th><th>수치 출처</th><th>미수집 월</th><th>최근 원자료</th></tr></thead><tbody>';
    html += list.map(x => {
      const n = MNUM[x.code] || {}, url = n.doc || x.last[8];
      const missing = months.filter(p => mnHeatValue(x.series.get(p)) === null).map(p => p.slice(2).replace('-', '.')).join(', ');
      return '<tr><td><button data-mcode="' + esc(x.code) + '">' + esc(x.ko) + '</button></td><td>' + x.coverage + '/24</td><td>' + esc((n.historyBase || n.base || '월매출') + (n.scope ? ' · ' + n.scope : '')) + '</td><td>' + esc(n.historySrc || n.src || '수치 미수집') + '</td><td>' + (missing || '없음') + '</td><td>' + (url ? '<a class="mpdf" target="_blank" rel="noopener" href="' + esc(url) + '">원문 ↗</a>' : '미확인') + '</td></tr>';
    }).join('') + '</tbody></table></div>';
  } else {
    const q0 = sort === 'cap' ? 'cap' : sort === 'month' && mnMonthSort.period === months[23] ? (mnMonthSort.direction === 'asc' ? 'dn' : 'up') : '';
    const quick = (k, t) => '<button type="button" data-mnquick="' + k + '"' + (q0 === k ? ' class="on"' : '') + '>' + t + '</button>';
    const form = mnFormTabs();
    if (mnForm === 'chart') {
      mnMore = null;
      host.innerHTML = '<div class="mvh"><b>회사별 월매출</b><span>' + list.length + '곳 · 전년동월비 % · 5년</span><div class="mvt">' +
        quick('cap', '시총 큰 순') + quick('up', '이번 달 많이 는 순') + quick('dn', '많이 준 순') + '</div>' + form + '</div>' + mnY5Cards(list);
      return;
    }
    const years = [];
    for (const p of months.slice(0, 23)) { const y = p.slice(0,4), e = years[years.length - 1]; if (e && e[0] === y) e[1]++; else years.push([y, 1]); }
    const th = (key, cls, text, span) => '<th scope="col"' + (span ? ' rowspan="2"' : '') + ' class="' + cls + '" aria-sort="' + mnSortAria(key, sort) +
      '"><button class="mnsort" data-mnsort="' + key + '"' + (key.length === 7 ? ' aria-label="' + key + ' 월매출 정렬"' : '') + '>' + text + '</button></th>';
    html += '<div class="mvh"><b>회사별 월매출</b><span>' + list.length + '곳 · 전년동월비 % · 24개월</span><div class="mvt">' +
      quick('cap', '시총 큰 순') + quick('up', '이번 달 많이 는 순') + quick('dn', '많이 준 순') + '</div>' + form + '</div>' +
      '<div class="mnboard" tabindex="0" aria-label="기업별 최근 24개월 월매출 비교표"><table class="mnmatrix"><colgroup><col style="width:var(--mn-company)"><col style="width:var(--mn-cap)">' +
      '<col>'.repeat(23) + '<col style="width:100px"></colgroup><thead><tr class="mny">' + th('name', '', '회사', 1) + th('cap', 'mncaphead', '시총', 1) +
      years.map(y => '<th class="mnyy" colspan="' + y[1] + '">' + (y[1] < 2 ? y[0].slice(2) : y[0]) + '년</th>').join('') +
      th(months[23], 'mnlatestcol', (+months[23].slice(5)) + '월', 1) + '</tr><tr class="mnm">' +
      months.slice(0, 23).map(p => th(p, p.endsWith('-01') ? 'mnyear' : '', (+p.slice(5)) + '월')).join('') + '</tr></thead><tbody>';
    row = x => {
      const n = MNUM[x.code] || {}, basis = n.historyBase || n.base || '월매출';
      return '<tr data-mrow="' + esc(x.code) + '"><th scope="row"><button class="mncompany" data-mcode="' + esc(x.code) + '" title="' + esc(x.orig + ' · ' + (n.scope || basis)) + '"><i>' + esc(x.code) + '</i><span>' + esc(x.ko) + '</span></button></th><td class="mncapcell">' + mnWon(x.cap) + '</td>' + months.map((p,i) => {
        const value = mnHeatValue(x.series.get(p));
        const rounded = value === null ? null : Math.round(value);
        // TDnet·JPX 공시 목록을 다 훑어 그 달 월차 공시가 **실제로 없었던** 칸은 「없음」(회원님 11/04: 더블체크해서 없다고 표기)
        const none = value === null && (D.monNone || {})[x.code] && D.monNone[x.code].includes(p);
        const label = rounded === null ? (none ? '없음' : '—') : (rounded > 0 ? '+' : '') + (rounded || 0) + (i === 23 ? '%' : '');
        const color = !rounded ? (value === null ? '#526980' : '#93a4b1') : Math.abs(value) >= 12 || i === 23 ? '#fff' : rounded > 0 ? '#ffb3bc' : '#a5e3c4';
        const bg = value === null ? 'transparent' : !rounded ? 'rgba(120,140,155,.08)' :
          'rgba(' + (rounded > 0 ? '240,67,90,' : '60,160,120,') + (.08 + Math.min(Math.abs(value), 30) / 30 * .62).toFixed(2) + ')';
        const tip = x.ko + ' · ' + p + ' · ' + basis + ' · ' + (n.scope || '') + ' · ' + (value === null ? (none ? '이 달은 월차 공시가 없음(TDnet·JPX 공시 목록 확인)' : mnHeatReason(x.code,p)) : '전년동월비 ' + (Math.round(value*10)/10) + '%');
        return '<td class="' + (value === null ? 'no ' : '') + (i === 23 ? 'mnlatestcol ' : '') + (p.endsWith('-01') ? 'mnyear' : '') + '" style="color:' + color + ';background:' + bg + '"><button class="mncell" data-mcode="' + esc(x.code) + '" data-mperiod="' + p + '" title="' + esc(tip) + '" aria-label="' + esc(tip) + '">' + label + '</button></td>';
      }).join('') + '</tr>';
    };
    html += list.slice(0, MN_FIRST).map(row).join('') + (list.length > MN_FIRST ? '<tr class="mnrest"><td colspan="26"></td></tr>' : '') + '</tbody></table></div>';
  }
  host.innerHTML = html;
  const board = host.querySelector('.mnboard:has(.mnmatrix)');
  const rest = list.length > MN_FIRST ? host.querySelector('.mnrest') : null;
  mnMore = null;
  if (board) {
    if (rest) mnFill(board, rest, list, row);
    board.scrollLeft = mnCompareScroll ? mnCompareScroll.left : board.scrollWidth;
    board.scrollTop = mnCompareScroll ? mnCompareScroll.top : 0;
    board.addEventListener('scroll', () => { mnCompareScroll = {left:board.scrollLeft, top:board.scrollTop}; }, {passive:true});
  }
}

function mnPctText(v) {
  if (v == null) return null;
  const d = v - 100;
  const n = Math.round(d);
  return {txt:(n >= 0 ? '+' : '') + n + '%', cls:n >= 0 ? 'up' : 'dn'};
}

addEventListener('keydown', e => { if (mnMore && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') mnMore(1e9); });      // 월매출 표 — 브라우저 찾기에는 다 있게

function mnLatestSnapshot(num, target) {
  if (!num || !num.verified || !num.latest) return '';
  const s = num.latest;
  if (target && s.period !== target) return '';
  const cells = [];
  if (s.rev != null)
    cells.push(['실제 월매출', mnFmtJPY(s.rev), '']);
  if (s.all != null) {
    const p = mnPctText(s.all);
    cells.push(['전점 YoY', p.txt, p.cls]);
  }
  if (s.same != null) {
    const p = mnPctText(s.same);
    cells.push(['기존점 YoY', p.txt, p.cls]);
  }
  if (s.all == null && s.same == null && s.yoy != null) {
    const p = mnPctText(s.yoy);
    cells.push([(s.base || num.base || '월매출') + ' YoY', p.txt, p.cls]);
  }
  if (!cells.length) return '';
  return '<div class="mnlatest">' +
    cells.map(x => '<div class="cell"><div class="lab">' + esc(x[0]) +
      '</div><div class="val ' + x[2] + '">' + esc(x[1]) + '</div></div>').join('') +
    '<div class="src">최신 ' + esc((s.period || target || '').replace('-', '.')) +
      ' · ' + esc(num.src || '') +
      (num.historySrc && num.historySrc !== num.src
        ? ' · 24개월 차트 ' + esc(num.historySrc)
        : '') + '</div></div>';
}

function mnQuality(num) {
  if (!num || !num.m || !num.m.length) return {have:0, total:24, gaps:24};
  const d = mnRecentDense(num.m, 24).m;
  const have = d.filter(Boolean).length;
  return {have:have, total:24, gaps:24-have};
}

function monthlyBlock(code) {
  const all = MN.filter(r => r[2] === code).sort((a,b) => a[0].localeCompare(b[0]));
  const num = MNUM[code];
  if (!all.length && !num) return mnOvBlock(code);
  const last = all.length ? all[all.length - 1] : null;
  const lr = num && num.m && num.m.length ? num.m[num.m.length - 1] : null;
  const target = last && last[5] || '';
  const current = lr && (!target || lr[0] === target);
  const verified = !!(num && num.verified && current);
  const stale = lr ? (MN_B - MN_KEY(lr[0]) >= 3) : false;
  let head = '<div class="finhead">월매출 <span class="dim">(月次)</span>';
  if (target) head += '<span class="now">대상 ' + esc(target.replace('-', '.')) + '</span>';
  const q = mnQuality(num);
  if (num) head += '<span class="mnquality' + (q.gaps ? ' warn' : '') + '">' +
                   '수집 ' + q.have + '/24개월' +
                   (q.gaps ? ' · ⚠ ' + q.gaps + '개월 미수집' : '') + '</span>';
  if (stale) head += '<span class="mnstale">⚠ 수치 이력이 오래됨</span>';
  head += '</div>';

  let stat = mnLatestSnapshot(num, target);
  if (!stat && verified) {
    const yoy = lr[2] == null ? null : lr[2] - 100;
    const ytxt = yoy == null ? '—' :
      '<span class="' + (yoy >= 0 ? 'up' : 'dn') + '">' +
      (Math.round(yoy) >= 0 ? '+' : '') + Math.round(yoy) + '%</span>';
    stat = '<div class="mstat"><div><div class="v">' +
      (lr[1] != null ? mnFmtJPY(lr[1]) : ytxt) + '</div>' +
      '<div class="k">' + esc(lr[0].replace('-', '.')) +
      (lr[1] != null ? ' 실제 월매출' : ' 월매출 YoY') + '</div></div>' +
      (lr[1] != null && yoy != null ? '<div class="r"><b>' + ytxt +
       '</b><div class="k">YoY</div></div>' : '') + '</div>';
  } else if (!stat && !verified) {
    const have = lr ? ' (자동 추출 이력은 ' + esc(lr[0].replace('-', '.')) + '까지)' : '';
    const why = current && num && !num.verified
      ? '최신월 수치는 잡혔지만 정합성 검증 중입니다.'
      : '최신 대상월 숫자를 아직 검증하지 못했습니다.';
    stat = '<p class="finnote">' + why + have + '</p>';
  }

  // 검증 실패한 자동 PDF 수치를 차트로 그리면 '검증중'이라고 해놓고 다시
  // 틀린 숫자를 보여주는 셈이다. 검증된 series 만 그린다.
  const chart = num && num.historyVerified && num.m && num.m.length
    ? '<div class="mnmodalchart">' + mnChart(num.m) + '</div>' : '';
  const src = last && last[8]
    ? '<div class="finlegend"><span class="src">' +
      (last[11] === 'official' ? '공식 발표일 ' + esc(last[0]) : '공식 발표일 미확인') +
      ' · 대상 ' + esc(last[5] || '—') +
      (num && num.src ? ' · 수치 ' + esc(num.src) : '') +
      '</span><a class="mpdf" href="' + esc(last[8]) +
      '" target="_blank" rel="noopener">' + esc(last[7] || '원문') +
      ' ↗</a></div>' : '';
  return '<div class="mndetail">' + head + (num && num.scope ? '<p class="finnote">비교 범위: ' + esc(num.scope) + ' · ' + esc(num.historyBase || num.base) + (num.note ? '<br>' + esc(num.note) : '') + '</p>' : '') + stat + chart + src + '</div>' + mnOvBlock(code);
}

function openMonthly(code) {
  const key = 'jp:' + code;
  const hit = ROWS.find(r => keyOf(r) === key);
  if (hit) {
    openModal(key, hit[0]);
    return;
  }
  // 실적 캘린더 범위 밖이라 ROWS 에 없는 회사도 월차 목록에서는 열려야 한다.
  const rows = MN.filter(r => r[2] === code).sort((a,b) => a[0].localeCompare(b[0]));
  if (!rows.length) return;
  if (!coReady(key)) { coNeed(key).then(() => openMonthly(code), () => {}); return; }      // 회사 소개 한 줄
  const r = rows[rows.length - 1];
  mdKey = key;
  mdHead('jp', r[3], code, r[4] && r[4] !== r[3] ? r[4] : '');
  mdInfo([['최근 월차 발표', r[11] === 'official' ? esc(r[0]) : '미확인'], ['대상월', esc(r[5] || '—')],
    r[9] && ['시가총액', capKo(r[9])], r[10] && ['업종', esc(r[10] === '情報通信' ? '정보·통신' : r[10])], ['시장', '일본']], key);
  const L = links('jp', code);
  const a1 = document.getElementById('mdLink1'), a2 = document.getElementById('mdLink2');
  a1.textContent = L[0]; a1.href = L[1];
  a2.textContent = L[2]; a2.href = L[3];
  mdPut(key, [monthlyBlock(code)].values(), 'new');
  mdTopUp(key);
  ccReset(null);
  mdShow();
}

let gMkt = '';
const gOpen = new Set();
function renderGroups() {
  // 종목마다 한 줄만 남긴다. 오늘 이후 일정이 있으면 그 중 가장 이른 것,
  // 없으면 가장 최근 과거 일정. VIEW가 날짜 오름차순이라 한 번만 훑으면 된다.
  const first = new Map();
  for (const r of VIEW) {
    if (!noteOf(r)) continue;
    const k = keyOf(r), cur = first.get(k);
    if (!cur || (cur[0] < D.today && (r[0] >= D.today || r[0] > cur[0]))) first.set(k, r);
  }
  const ms = onMkts().filter(m => [...first.values()].some(r => r[9] === m));
  const m = ms.includes(gMkt) ? gMkt : ms[0];                  // 나라는 하나씩(12/24) — 다 이으면 화면 여덟 장 길이였다
  mktTabs('gTabs', ms, m);
  const per = {};
  let shown = 0;
  for (const [k, r] of first) if (r[9] === m) (per[NOTE[k][2]] = per[NOTE[k][2]] || []).push(r);
  const row = r => {
    const nt = NOTE[keyOf(r)], past = r[0] < D.today;
    // 칩·표와 같은 data-key/data-date — 이벤트 위임이 그대로 받아 같은 상세창을 연다
    return '<div class="grow" data-key="' + esc(keyOf(r)) + '" data-date="' + r[0] + '" title="' + esc(nt[1] + ' · ' + r[4]) + '"><span class="gc">' + esc(r[1]) + '</span>' +
      '<span class="gk">' + esc(nt[0]) + '</span><span class="gd' + (past ? ' past' : '') + '">' + +r[0].slice(5, 7) + '/' + +r[0].slice(8) +
      '<small>' + '일월화수목금토'[new Date(r[0] + 'T00:00:00Z').getUTCDay()] + '</small></span></div>';
  };
  const N = 7;
  const html = (D.groupOrder[m] || []).filter(g => per[g]).map(g => {
    const rs = per[g].sort((a, b) => a[0] < b[0] ? -1 : 1), next = rs.filter(r => r[0] >= D.today), past = rs.filter(r => r[0] < D.today).reverse();
    shown += rs.length;
    const id = m + '|' + g, all = gOpen.has(id + '|n'), po = gOpen.has(id + '|p');
    const top = next.length ? next : past, rest = top.length - N;       // 앞으로 나올 곳이 없는 테마는 최근 발표를 바로 보인다
    const btn = (w, on, t) => '<button type="button" data-gopen="' + esc(id + '|' + w) + '">' + t + (on ? ' ▴' : ' ▾') + '</button>';
    return '<div class="gbox m-' + m + '"><h3>' + esc(g) + '<span class="gn">' + rs.length + '종목</span></h3>' +
      (all ? top : top.slice(0, N)).map(row).join('') + (next.length && po ? past.map(row).join('') : '') +
      '<div class="gmore">' + (rest > 0 ? btn('n', all, all ? '접기' : '나머지 ' + rest + '곳') : '') +
      (next.length && past.length ? btn('p', po, '이미 발표 ' + past.length + '곳') : '') + '</div></div>';
  }).join('');
  document.getElementById('groups').innerHTML = html ? '<div class="groups">' + html + '</div>' : '<div class="empty">수집된 주목종목 일정이 없습니다.</div>';
  document.getElementById('gMeta').textContent = shown + '종목';
}
/* 제목 오른쪽 나라 단추 — 현황판·테마별이 같이 쓴다 */
function mktTabs(id, ms, on) {
  document.getElementById(id).innerHTML = ms.map(m => '<button type="button" data-mt="' + m + '" class="' + (m === on ? 'on' : '') + '">' + FL(m) + ' ' + esc(MKT[m].ko) + '</button>').join('');
}
document.getElementById('gTabs').addEventListener('click', e => { const b = e.target.closest('[data-mt]'); if (b) { gMkt = b.dataset.mt; renderGroups(); } });
document.getElementById('groups').addEventListener('click', e => {
  const b = e.target.closest('[data-gopen]'); if (!b) return;
  const k = b.dataset.gopen; gOpen.has(k) ? gOpen.delete(k) : gOpen.add(k); renderGroups();
});

/* ── 일자별 막대 — 11주를 한 화면에(12/24). 막대 높이는 보이는 기간 안에서 견준다: 예전엔 1년치 최고(실적철)에 맞춰
   평소 주가 바닥에 깔렸다. 캘린더의 주를 옮기면 그 주로 다시 맞춘다. ───────────────────── */
let dyFrom = '', dyWeek = '', dyW = 0;
/* 막대 위 숫자가 겹치지 않게 — 칸보다 넓은 숫자는 조금 줄이고, 옆 숫자와 높이까지 비슷하면 하나를 한 줄 올린다.
   hs: 막대 높이, ns: 건수, pitch: 막대 한 칸 폭 → [글자 크기, 올릴 px] */
function dyLab(hs, ns, pitch) {
  const f = ns.map(v => Math.min(15, (pitch + 3) / (String(v).length * .58))), w = ns.map((v, i) => String(v).length * .58 * f[i]), y = hs.slice();
  for (let t = 0; t < 12; t++) for (let i = 1; i < ns.length; i++) {
    if (!ns[i] || !ns[i - 1] || (w[i] + w[i - 1]) / 2 <= pitch - 1 || Math.abs(y[i] - y[i - 1]) >= 14) continue;
    const up = y[i] === y[i - 1] ? (i % 2 ? i : i - 1) : y[i] > y[i - 1] ? i : i - 1;
    y[up] = y[up === i ? i - 1 : i] + 14;
  }
  return ns.map((v, i) => [f[i], y[i] - hs[i]]);
}
function renderBars() {
  const el = document.getElementById('bars'), N = 11;
  const add = (d, n) => new Date(Date.parse(d + 'T00:00:00Z') + n * 864e5).toISOString().slice(0, 10);
  const mon = d => add(d, -((new Date(d + 'T00:00:00Z').getUTCDay() + 6) % 7));
  const sel = mon(week);
  if (dyWeek !== week || !dyFrom) { dyFrom = add(sel, -14); dyWeek = week; }
  const ok = new Set(onMkts().flatMap(m => D.okDays[m] || [])), cnt = d => ok.has(d) ? (byDate.get(d) || []).length : 0;
  const md = d => +d.slice(5, 7) + '/' + +d.slice(8);
  const ws = Array.from({ length: N }, (_, i) => {
    const s = add(dyFrom, i * 7), days = [];
    for (let j = 0; j < 7; j++) { const d = add(s, j), v = cnt(d); if (j < 5 || v) days.push([d, v]); }
    return [s, days];
  });
  const max = Math.max(1, ...ws.flatMap(w => w[1].map(x => x[1])));
  document.getElementById('dyMeta').textContent = dyFrom.slice(0, 4) + '년 ' + md(dyFrom) + ' ~ ' + md(add(dyFrom, N * 7 - 3));
  dyW = el.clientWidth || 1200;
  el.innerHTML = ws.map(([s, days]) => {
    const hs = days.map(x => x[1] ? Math.max(3, x[1] / max * 100) : 0), lb = dyLab(hs, days.map(x => x[1]), (dyW / N - 6) / days.length);
    return '<div class="dyc' + (s === sel ? ' on' : '') + '" data-dw="' + s + '"><div class="b">' + days.map(([d, v], i) =>
      '<div title="' + d + ' · ' + v + '건"><b style="font-size:' + lb[i][0].toFixed(1) + 'px;margin-bottom:' + lb[i][1].toFixed(1) + 'px">' + (v || '') + '</b><i style="height:' + hs[i].toFixed(1) + 'px"></i></div>').join('') +
      '</div><p>' + md(s) + ' ~ ' + md(add(s, 4)) + '<small>' + days.reduce((a, x) => a + x[1], 0).toLocaleString() + '건</small></p></div>';
  }).join('');
}
addEventListener('resize', () => { const w = document.getElementById('bars').clientWidth; if (w && dyFrom && Math.abs(w - dyW) > 20) renderBars(); });
function dyMove(n) {
  if (n) dyFrom = new Date(Date.parse(dyFrom + 'T00:00:00Z') + n * 7 * 864e5).toISOString().slice(0, 10);
  else { const d = new Date(D.today + 'T00:00:00Z'); dyFrom = new Date(+d - ((d.getUTCDay() + 6) % 7 + 14) * 864e5).toISOString().slice(0, 10); }
  renderBars();
}
document.getElementById('dyTabs').addEventListener('click', e => { const b = e.target.closest('[data-dy]'); if (b) dyMove(+b.dataset.dy); });

/* ── 전체 표 ──────────────────────────────────────────────── */
let sortKey = 0, sortDir = 1;
function renderTable() {
  if (!document.getElementById('tBody')) return;          // 전체 종목 표는 지웠다(11/29)
  const q = document.getElementById('q').value.trim().toLowerCase();
  const fs = document.getElementById('fSector').value;
  const fm = document.getElementById('fMarket').value;
  const fk = document.getElementById('fKind').value;
  const tb = document.getElementById('tBig').checked;
  const tf = document.getElementById('tFuture').checked;

  let list = VIEW.filter(r => {
    if (!passCap(r)) return false;
    if (fs && r[5] !== fs) return false;
    if (fm && r[6] !== fm) return false;
    if (fk && r[4] !== fk) return false;
    if (tb && !noteOf(r)) return false;
    if (tf && r[0] < D.today) return false;
    if (q) {
      const nt = noteOf(r), en = nt ? nt[1] : '';
      if (!(r[1] + r[2] + r[7] + en).toLowerCase().includes(q)) return false;
    }
    return true;
  });

  list.sort((a, b) => {
    const x = a[sortKey], y = b[sortKey];
    if (x === y) return a[0] < b[0] ? -1 : 1;
    return (x < y ? -1 : 1) * sortDir;
  });

  const CAP = 600;
  document.getElementById('tBody').innerHTML = list.slice(0, CAP).map(r => {
    const k = keyOf(r), nt = NOTE[k];
    return '<tr class="m-' + r[9] + '" data-key="' + esc(k) + '" data-date="' + r[0] + '">' +
      '<td class="dim">' + r[0] + '</td>' +
      '<td class="mcell">' + FL(r[9]) + ' ' + esc(MKT[r[9]].ko) + '</td>' +
      '<td class="code' + (nt ? ' big' : '') + '">' + esc(r[1]) + '</td>' +
      '<td class="' + (r[8] === 0 ? 'guess' : '') + '">' + esc(r[2]) + '</td>' +
      '<td class="jp">' + (r[7] === r[2] ? '' : esc(r[7])) + '</td>' +
      '<td>' + timeTag(r) + '</td>' +
      '<td><span class="qtag' + (r[4] === '본결산' ? ' q4' : '') + '">' + esc(r[4]) + '</span></td>' +
      '<td class="dim">' + esc(r[3]) + '</td>' +
      '<td class="dim">' + esc(r[5]) + '</td>' +
      '<td class="dim">' + esc(r[6]) + '</td></tr>';
  }).join('');
  document.getElementById('tCnt').innerHTML =
    '<b>' + list.length.toLocaleString() + '</b>건' +
    (list.length > CAP ? ' 중 ' + CAP + '건 표시 (검색으로 좁혀보세요)' : '');
}

/* ── 상세 모달 ────────────────────────────────────────────── */
let mdKey = null;

/* 시장마다 볼 곳이 다르다. [종목정보 이름, URL, 공시 이름, URL] */
function links(m, code) {
  if (m === 'jp') return ['닛케이 종목정보', 'https://www.nikkei.com/nkd/company/?scode=' + code,
                          '적시공시', 'https://www.nikkei.com/nkd/company/kigyo/?scode=' + code];
  if (m === 'us') return ['나스닥 종목정보',
                          'https://www.nasdaq.com/market-activity/stocks/' + code.toLowerCase(),
                          'SEC 공시',
                          'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&ticker=' +
                          code + '&type=10-&dateb=&owner=include&count=40'];
  if (m === 'eu') { const c = (D.euSa || {})[code] || ''; return ['stockanalysis 종목정보', 'https://stockanalysis.com/quote/' + c + '/',
                          '실적 표', 'https://stockanalysis.com/quote/' + c + '/financials/?p=quarterly']; }
  if (m === 'kr') return ['네이버 증권', 'https://finance.naver.com/item/main.naver?code=' + code,
                          'DART 공시', 'https://dart.fss.or.kr/dsab007/main.do?option=corp&textCrpNm=' + encodeURIComponent((rowOfKey('kr:' + code) || [])[2] || code)];
  return ['HKEX 종목정보',
          'https://www.hkex.com.hk/Market-Data/Securities-Prices/Equities/Equities-Quote?sym=' +
          String(code).replace(/^0+/, '') + '&sc_lang=en',
          '홍콩 공시(HKEXnews)',
          'https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=en'];
}

/* 상세창을 열면 실시간 서버에 그 회사의 최신 자료(가이던스 변천·옛 분기)를 바로 묻는다 — 빌드(몇 분)를
   기다리지 않게. 받으면 비어 있던 것만 채우고 창을 다시 그린다. 서버가 안 닿으면 페이지에 실린 것 그대로. */
const CO = {}, GHS = {}, NOG = {}, GQS = {}, GRS = {}, LQ = {};
// 실시간 시총 — 상세창을 열 때 서버가 주는 지금 주가 × 주식 수(연간 표 소스의 시총 ÷ 주가), 지금 환율로 원화.
// 주식 수를 모르면 null — 그때는 빌드 때 시총을 그날 환율로 쓴다(위·아래가 같은 값).
function liveCap(k) {
  const q = LQ[k], F = D.ann && D.ann[k];
  if (!q || !q.px || !F || !F.p || !F.m) return null;
  const local = F.m / F.p * q.px;
  if (!q.fx || !q.usd) return null;
  return { local, krw: local * q.fx, usdB: local * q.fx / q.usd / 1e9, t: q.t };
}
function capNow(k, b) {
  // b: 빌드 때 시총(십억 달러). 반환: {usdB, krw, live}
  const L = liveCap(k);
  if (L) return { usdB: L.usdB, krw: L.krw, live: L.t || '실시간' };
  return b ? { usdB: b, krw: b * 1e9 * D.usdKrw, live: '' } : null;
}
const qkey = l => { const m = /^(\d)Q(\d\d)$/.exec(l || ''); return m ? +m[2] * 4 + +m[1] : 0; };
function coLoad(k) {
  if (!RT || CO[k]) return;
  CO[k] = 1;
  fetch(RT + '/api/co?key=' + encodeURIComponent(k), { cache: 'no-store' }).then(r => r.json()).then(j => {
    let ch = false;
    if (j.guide && Object.keys(j.guide).length) { GHS[k] = j.guide; ch = true; }
    if (j.noGuide) { NOG[k] = j.noGuide; ch = true; }
    if (j.gq && Object.keys(j.gq).length) { GQS[k] = j.gq; ch = true; }
    if (j.gr && Object.keys(j.gr).length) { GRS[k] = j.gr; ch = true; }
    if (j.q && j.q.px) { LQ[k] = j.q; ch = true; }
    const f = D.fin[k];
    if ((j.fin || []).length && (!f || f.freq === 'Q')) {
      const g = D.fin[k] = f || { freq: 'Q', cur: 'JPY', points: [] };
      const have = new Set((g.points || []).map(p => p[0]));
      // 이미 가진 다른 분기와 매출·영업이익이 똑같은 점은 같은 분기를 다른 이름으로 붙인 것 — 싣지 않는다(11/04 재팬아이웨어 3Q26)
      const dup = p => (g.points || []).some(q => q[0] !== p[0] && q[1] && p[1] && Math.abs(q[1] - p[1]) <= Math.abs(q[1]) * 0.001);
      j.fin.forEach(p => { if (!have.has(p[0]) && !dup(p)) { g.points.push(p); ch = true; } });
      g.points.sort((a, b) => qkey(a[0]) - qkey(b[0]));
    }
    if (ch && mdKey === k) {
      const r = rowOfKey(k);
      if (r) openModal(k, r[0]);
    }
  }).catch(() => { CO[k] = 0; });
}
let mdWait = null;
function mdGo() {                                // 기다리던 상세창의 자료가 왔다 — 아직 그 창이 열려 있으면 그린다
  const w = mdWait;
  if (!w || !D_FULL || !coReady(w[0])) return;
  mdWait = null;
  if (mdKey === w[0]) openModal(w[0], w[1]);      // 닫으면 mdKey 가 비므로 다시 뜨지 않는다
}
/* ── 상세창 그림 넣기 — 보이는 것부터(회원님 12/29 "회사 누를때 빠른게 중요한건데") ──
   누르면 첫 화면 몫만 바로 그리고, 나머지는 화면에 뜬 뒤 한 덩어리씩 잇는다(mdPump). 같은 회사를 다시 그릴 때
   (실시간 주가가 왔을 때 · 범례를 끌 때 · 기간을 끌 때)는 글이 달라진 덩어리만 갈아 끼운다 — 보던 자리와 끈 범례가 그대로 남는다.
   **#mdFin 의 innerHTML 을 직접 쓰지 말 것** — mdPut 이 무엇이 들어 있는지 알아야 한다. 까닭·숫자는 docs/notes/screen.md 「빨리 누르기」. */
let MDP = null;                                  // { k 회사, it 남은 덩어리, p [[글, 요소들]…] 지금 것, old 앞에 그린 것, at 이 뒤에 붙인다, end 다 되면 할 일 }
const mdSame = (a, b) => a === b || Math.abs(a.length - b.length) < 99 && a.replace(/data-sid="sg\d+"/g, '') === b.replace(/data-sid="sg\d+"/g, '');
function* mdGen(m, code) { yield* finGen(m, code); if (m === 'jp') yield monthlyBlock(code); }
function mdClear() { MDP = null; for (const id of ['mdList', 'mdFin']) document.getElementById(id).innerHTML = ''; }
/* 덩어리 하나를 만들어 제자리에 넣는다. 반환: 새로 넣은 요소들 · 0 첫 화면 끝 · null 다 끝남 */
function mdStep(P) {
  const x = P.it.next(), el = document.getElementById('mdFin');
  if (x.done) { P.old.slice(P.p.length).forEach(o => o[1].forEach(n => n.remove())); P.old = []; P.it = null; return null; }
  if (x.value === 0) return 0;
  const h = x.value || '', o = P.old[P.p.length];
  if (P.at && P.at.parentNode !== el) P.at = P.p.flatMap(c => c[1]).filter(n => n.parentNode === el).pop() || null;      // 주가가 없는 회사는 그 칸을 뺀다(pxFill)
  let c = o, out = [];
  if (!o || !mdSame(o[0], h)) {
    const t = document.createElement('template');
    t.innerHTML = h;
    c = [h, out = [...t.content.childNodes]];
    P.at ? P.at.after(...out) : el.prepend(...out);
    if (!o || o[1].some(n => n.esNew)) out.forEach(n => { n.esNew = 1; });      // 아직 안 보여 준 그림 — motion.js 가 처음 보일 때 한 번 움직인다
    if (o) o[1].forEach(n => n.remove());
  } else o[1].forEach(n => n.classList && n.classList.contains('ghslot') && delete n.dataset.done);      // 가이던스는 서버에서 새로 왔을 수 있다 — ghFill 이 다시 본다
  P.p.push(c);
  for (const n of c[1]) if (n.parentNode === el) P.at = n;
  return out;
}
function mdPut(k, it, how) {                     // how: 'new' 새 회사 — 첫 화면부터 · 'all' 바뀐 곳만 지금 다 · 'again' 바뀐 곳만 나눠서
  const el = document.getElementById('mdFin'), Q = MDP;
  if (how !== 'new' && !(Q && Q.k === k)) how = 'new';
  if (how === 'new') { if (PH) phFit(); el.textContent = ''; }      // 보이는 화면의 크기는 창을 채우기 전에 잰다 — 채운 뒤 재면 그 자리에서 창 전체를 한 번 더 앉힌다
  const P = MDP = { k, it, p: [], old: how === 'new' ? [] : Q.p.concat(Q.old.slice(Q.p.length)), at: null, end: how === 'new' ? null : Q.end };
  if (how !== 'new' && mdTop && mdTop[1].parentNode === el) P.at = mdTop[1];
  const all = how === 'all' || how === 'new' && navigator.webdriver;      // 그림 찍는 서버(텔레그램)는 한 번에 다 그린 창을 찍는다
  let r = [];
  if (how !== 'again') while ((r = mdStep(P)) !== null) if (r === 0 && !all) break;
  if (P.it) mdPump(P); else mdEnd(P);
}
function mdPump(P) {
  requestAnimationFrame(() => setTimeout(() => {
    if (MDP !== P || !P.it) return;
    const t = performance.now();
    let r = [];
    try { do r = mdStep(P); while (r !== null && !(r && r.length) && performance.now() - t < 8); }      // 그대로 둔 덩어리는 거저라 이어서
    catch (e) { r = null; P.it = null; setTimeout(() => { throw e; }); }      // 아래쪽 그림 하나가 틀려도 위는 그대로 둔다
    if (r && r.length && PH) phFitWide(r);
    if (P.it) mdPump(P); else mdEnd(P);
  }));
}
function mdEnd(P) { const f = P.end; P.end = null; if (f) mdIdle(f); }
const mdIdle = f => window.requestIdleCallback ? requestIdleCallback(f, { timeout: 1200 }) : setTimeout(f, 60);
function mdFlush() {                             // 남은 것을 지금 다 — 창을 닫거나 다 그려진 창이 필요할 때
  const P = MDP;
  if (!P) return;
  const n = [];
  while (P.it) { const r = mdStep(P); if (r) n.push(...r); }
  if (n.length && PH) phFitWide(n);
  const f = P.end; P.end = null; if (f) f();
}
/* 창을 보이게 하고 맨 위로. 크기를 재는 일은 여기서 한 번에 몰아 한다 — 고치고 재고를 번갈아 하면 그때마다 창 전체를 다시 앉힌다 */
function mdShow() {
  const back = document.getElementById('mdBack'), md = back.querySelector('.md');
  back.hidden = false;
  if (PH) { phOpenSet(); phFitWide([...document.getElementById('mdFin').children]); }
  // 새 회사는 늘 맨 위에서 — 앞 회사를 내려 보던 자리에서 시작하던 것(회원님 11/29). 그림이 늦게 차도 한 번 더.
  md.scrollTop = 0;
  requestAnimationFrame(() => { md.scrollTop = 0; });
}
let mdTop = null;                                // 창이 다 그려지면 맨 위에 붙일 한 줄(월매출 칸을 눌렀을 때) — [종목, 줄]
function mdTopUp(k) { if (mdTop && mdTop[0] === k) document.getElementById('mdFin').prepend(mdTop[1]); else mdTop = null; }      // 주가가 와서 창을 다시 그려도 남는다. 닫거나 다른 회사를 열면 비운다
/* 상세창 위 한 줄(이름·코드)과 정보 칸 — openModal·openMonthly 가 같이 쓴다 */
function mdHead(m, name, code, sub) {
  const t = document.getElementById('mdTitle'), s = document.getElementById('mdSub');
  t.innerHTML = FL(m) + '<span>' + esc(name) + '</span><span class="cd m-' + m + '">' + esc(code) + '</span>';
  s.textContent = s.title = sub;
}
/* 회사 소개 상자 — 하는 일이 크게, 업종·시장이 옆에(회원님 12/24 시안 「나」) */
function coHero(rows, k) {
  const get = n => (rows.find(x => x[0] === n) || [])[1] || '';
  const sec = get('업종'), mk = get('시장'), rest = rows.filter(x => x[0] !== '업종' && x[0] !== '시장');
  const ko = (D.descKo && D.descKo[k] || '').trim(), raw = ko ? '' : (D.desc && D.desc[k] || '').trim();
  const cut = /^(.{4,}?[가-힣)\]])\.\s+(.+)$/.exec(ko);             // 첫 문장을 크게, 나머지는 아랫줄에
  const main = (cut ? cut[1] : ko || raw).replace(/([가-힣)\]])\.$/, '$1'), more = cut ? cut[2].replace(/\.$/, '') : '';
  const big = main || sec;                                        // 소개가 없는 회사는 업종을 크게
  return '<div class="cohd"><div class="cot">' + (sec && main ? '<span class="cos">' + sec + '</span>' : '') +
    (mk ? '<span class="com">' + mk + '</span>' : '') + rest.map(x => '<span class="cor">' + x[0] + '<b>' + x[1] + '</b></span>').join('') + '</div>' +
    (big ? '<div class="cob"><p class="co1' + (raw ? ' raw' : main.length > 60 ? ' s3' : main.length > 31 ? ' s2' : '') + '">' + (main ? esc(main) : big) + '</p>' +
      (more ? '<p class="co2">' + esc(more) + '</p>' : '') + '</div>' : '') + '</div>';
}
function mdInfo(rows, k) {
  document.getElementById('mdList').innerHTML = coHero(rows.filter(Boolean), k);
}

function openModal(k, dt) {
  const r = (byDate.get(dt) || []).find(x => keyOf(x) === k) || rowOfKey(k);
  if (!r) return;
  mdKey = k;
  if (!D_FULL || !coReady(k)) {               // 자료가 아직 오는 중 — 창만 먼저 열고, 다 오면(esFull·mdGo) 다시 연다
    mdWait = [k, dt];
    const shell = () => {
      if (mdKey !== k || !mdWait || mdWait[0] !== k) return;
      mdHead(r[9], r[2], r[1], '불러오는 중…');
      mdClear();
      document.getElementById('mdTabs').hidden = true;
      document.getElementById('mdBack').classList.add('mdwait');      // 내용이 들어올 자리의 윤곽(1/2 회원님)
      document.getElementById('mdBack').hidden = false;
    };
    // 닫힌 창에 남은 앞 회사 그림은 먼저 비운다 — 텔레그램 그림을 찍는 서버가 앞 회사 것을 찍지 않게
    if (document.getElementById('mdBack').hidden) mdClear();
    if (D_FULL) setTimeout(shell, 150); else shell();      // 조각은 대개 이 안에 온다 — 빈 창을 먼저 그렸다 다시 그리면 두 번 일이다
    coNeed(k).then(mdGo, () => {
      shell();
      document.getElementById('mdBack').classList.remove('mdwait');
      if (mdWait && mdWait[0] === k && mdKey === k) document.getElementById('mdFin').innerHTML = '<p class="finnote">자료를 못 불러왔습니다. 창을 닫고 다시 눌러 주세요.</p>';
    });
    return;
  }
  document.getElementById('mdBack').classList.remove('mdwait');
  try { coLoad(k); } catch (e) {}
  const nt = NOTE[k], m = r[9], code = r[1];
  mdHead(m, r[2], code, altOf(r).concat(r[8] === 0 ? ['한글 표기는 기계 변환'] : []).join(' · '));
  const dd = Math.round((parse(r[0]) - parse(D.today)) / 86400000);
  const dn = doneInfo(r);
  const fcst = fcstTable(m, code);
  mdInfo([                                          // 발표일·분기·테마 줄은 뺐다(회원님 11/03)
    !r[0] && ['실적 발표일', '아직 잡히지 않음 <span class="dim">' + (m === 'kr' ? '(발표일 공시를 아직 못 받은 회사)' : '(실적 캘린더에 날짜가 없는 회사)') + '</span>'],
    r[10] && ['발표 시각', (r[13] ? esc(r[12].slice(5).replace('-', '/')) + ' ' + r[13] + (r[14] === 2 ? ' (회사 예정 시각)' : r[14] ? ' (실제 공시 시각)' : '경') + ' · ' : '') + esc(r[10])],
    // 연간 표 위에 시총 상자가 있으면 여기서는 뺀다 — 같은 값이 두 번 나왔다
    !fcst.includes('class="capbox"') && (r[11] || liveCap(k)) && ['시가총액', capKo(r[11], k)],
    r[5] && ['업종', esc(r[5] === '情報通信' ? '정보·통신' : r[5])],
    ['시장', esc(MKT[m].ko) + (r[6] ? ' · ' + esc(r[6]) : '')]], k);
  const L = links(m, code);
  const a1 = document.getElementById('mdLink1'), a2 = document.getElementById('mdLink2');
  a1.textContent = L[0]; a1.href = L[1];
  a2.textContent = L[2]; a2.href = L[3];
  if (!MD_FIN || MD_FIN[0] !== m || MD_FIN[1] !== code) FIN_OFF = new Set();
  MD_FIN = [m, code];
  const again = MDP && MDP.k === k && !document.getElementById('mdBack').hidden;      // 열어 둔 그 회사 창 — 실시간 주가·새 실적이 왔다
  mdPut(k, mdGen(m, code), again ? 'again' : 'new');
  if (again) { if (CC.k !== k) ccReset(k); return; }
  mdTopUp(k);
  ccReset(k);
  mdShow();
}

/* ── 컨콜 탭(12/11) ──────────────────────────────────────────
   결산설명회 질의응답을 AI 가 한글로 정리한 것. 알맹이는 data/qa/<시장>_<코드>.json 에 있고 탭을 누를 때만 받는다.
   D.qa 에 있는 종목에만 탭이 보인다. 분기별 톤 표: 자신 있음(진한 파랑) · 중립 · 자신 없음(옅은) — 회원님이 정한 색. */
var CC = { k: null, j: {}, tab: 'fin', m: 'qa', pw: '' };
const hasConf = k => !!(CC.pw && k && D.conf && D.conf[k]);
function ccReset(k) {
  CC.k = k; CC.tab = 'fin'; CC.m = hasConf(k) && !(D.qa && D.qa[k]) ? 'conf' : 'qa';
  const has = !!(k && D.qa && D.qa[k] || hasConf(k));
  const tabs = document.getElementById('mdTabs');
  tabs.hidden = !has;
  tabs.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.p === 'fin'));
  document.getElementById('mdFin').hidden = false;
  document.getElementById('mdList').hidden = false;
  const cc = document.getElementById('mdCC'); cc.hidden = true; cc.innerHTML = '';
}
function ccTab(p) {
  CC.tab = p;
  document.querySelectorAll('#mdTabs button').forEach(b => b.classList.toggle('on', b.dataset.p === p));
  document.getElementById('mdFin').hidden = p !== 'fin';
  document.getElementById('mdList').hidden = p !== 'fin';
  document.querySelector('#mdBack .md').scrollTop = 0;
  if (p === 'fin' && PH) phFitWide([...document.getElementById('mdFin').children]);      // 가려진 동안 이어 그린 그림은 크기를 못 쟀다
  const cc = document.getElementById('mdCC'); cc.hidden = p !== 'cc';
  if (p !== 'cc') return;
  ccLoad();
}
/* 실적 콜(data/qa)과 콘퍼런스(data/conf) — 둘 다 있는 회사에만 단추가 뜬다. 자료는 누를 때 받는다. */
function ccLoad() {
  const k = CC.k, m = CC.m, id = m + '/' + k, cc = document.getElementById('mdCC');
  const bar = D.qa && D.qa[k] && hasConf(k) ? '<div class="ccmode"><button type="button" data-m="qa"' + (m === 'qa' ? ' class="on"' : '') + '>실적 콜</button><button type="button" data-m="conf"' + (m === 'conf' ? ' class="on"' : '') + '>콘퍼런스</button></div>' : '';
  const put = h => { if (CC.k === k && CC.m === m && CC.tab === 'cc') cc.innerHTML = bar + h; };
  const draw = j => put(m === 'conf' ? confHtml(j) : ccHtml(k, j));
  if (CC.j[id]) return draw(CC.j[id]);
  put('<p class="dim">불러오는 중…</p>');
  fetch('./data/' + m + '/' + encodeURIComponent(k.replace(':', '_')) + (m === 'conf' ? '.txt?t=' : '.json?t=') + Math.floor(Date.now() / 6e5)).then(r => !r.ok ? Promise.reject(r.status) : m === 'conf' ? r.text().then(x => confOpen(x, CC.pw)) : r.json())
    .then(j => { CC.j[id] = j; draw(j); })
    .catch(() => put('<p class="dim">' + (m === 'conf' ? '콘퍼런스' : '컨콜') + ' 정리를 못 불러왔습니다.</p>'));
}
/* 콘퍼런스는 회원님만 본다 — 파일이 잠겨 있고(conf_us.py 의 seal: openssl aes-256-cbc · PBKDF2-SHA256) 전용 링크(주소 끝 #k=…)를
   기기마다 한 번 누르면 열쇠를 기억한다. 열쇠가 없는 사람에게는 단추도 안 보인다. 간판 주소(earning-samurai.github.io)도 열쇠를 기억했다 넘겨준다. */
async function confOpen(txt, pw) {
  const b = Uint8Array.from(atob(txt.trim()), c => c.charCodeAt(0));          // "Salted__" + 소금 8 + 잠근 글
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw), 'PBKDF2', false, ['deriveBits']);
  const kv = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: b.slice(8, 16), iterations: 10000 }, base, 384);
  const key = await crypto.subtle.importKey('raw', kv.slice(0, 32), 'AES-CBC', false, ['decrypt']);
  return JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: 'AES-CBC', iv: kv.slice(32) }, key, b.slice(16))));
}
function confTake() {                       // 주소의 #k=… 를 받아 기억하고 주소에서는 지운다
  const m = /^#k=([\w-]{20,})$/.exec(location.hash);
  if (m) { CC.pw = m[1]; try { localStorage.setItem('esConf', CC.pw); } catch (e) {} history.replaceState(null, '', location.pathname + location.search); }
  else if (!CC.pw) try { CC.pw = localStorage.getItem('esConf') || ''; } catch (e) {}
}
confTake();
addEventListener('hashchange', confTake);
function ccQs(last, n) {               // last 를 끝으로 하는 연속 n 분기(오래된 것부터)
  const m = /^(\d)Q(\d\d)$/.exec(last); if (!m) return [];
  let q = +m[1], y = +m[2]; const out = [];
  for (let i = 0; i < n; i++) { out.unshift(q + 'Q' + String(y).padStart(2, '0')); if (--q < 1) { q = 4; y--; } }
  return out;
}
/* 문장마다 줄바꿈 · ==핵심 구절== 은 노란 형광(12/12 — 닌텐도 예시 모양) */
const ccTx = t => esc(t).replace(/==(.+?)==/g, '<mark>$1</mark>').replace(/\n/g, '<br>');
const CCLV = { g: '자신 있음', n: '중립', w: '자신 없음' };
// 12/12 회원님: 형광이 잘 안 보인다 · 말한 사람을 문장 속 (이름) 말고 · 핵심이 줄글이라 한눈에 안 들어온다 · 1분 브리프처럼 강조 인용을 먼저.
// 새 판(일본 VER 4 · 미국 VER 3)은 a 가 [{who, s}] 덩어리, core 가 [{h, s, c}], quotes 가 따로 있다. 옛 판(글 하나)도 그린다.
const ccAns = x => {
  const segs = Array.isArray(x.a) ? x.a : [{ who: x.who || '', s: x.a || '' }];
  return segs.map(g => '<div class="seg">' + (g.who ? '<span class="spk">' + esc(g.who) + '</span>' : '') + '<div>' + ccTx(g.s) + '</div></div>').join('');
};
const ccCore = core => {
  if (!(core || []).length) return '';
  return '<div class="cchd">요약</div><div class="cccore">' + core.map(c => typeof c === 'string'
    ? '<div class="it n"><b></b><span>' + esc(c) + '</span></div>'
    : '<div class="it ' + (c.c || 'n') + '"><b>' + esc(c.h || '') + '</b><span>' + esc(c.s || '') + '</span></div>').join('') + '</div>';
};
const CCTAG = { 주목: 'g', 필독: 'y', 경고: 'r' };
const ccQuo = e => (e.quotes || []).length ? '<div class="cchd">핵심</div><div class="ccquo">' + e.quotes.map(x =>
  '<div class="qc ' + (CCTAG[x.tag] || 'g') + '"' + (x.n ? ' data-ev="' + e.q + '" data-n="' + x.n + '"' : '') + '>' +
  '<div class="hd"><span class="tg">' + esc(x.tag || '주목') + '</span>' + (x.why ? '<b>' + esc(x.why) + '</b>' : '') + '</div>' +
  '<div class="qt">“' + ccTx(x.q) + '”</div>' + (x.who ? '<div class="by">' + esc(x.who) + '</div>' : '') + '</div>').join('') + '</div>' : '';
const ccQas = e => {
  const ts = []; (e.qa || []).forEach(x => { if (!ts.includes(x.t)) ts.push(x.t); });
  return (!(e.qa || []).length ? '' : '<div class="ccchips"><button type="button" class="on" data-f="">전체 ' + (e.qa || []).length + '</button>' +
      ts.map(t => '<button type="button" data-f="' + esc(t) + '">' + esc(t) + '</button>').join('') + '</div>') +   // 발표자료만으로 정리한 칸은 문답이 없다(12/12)
      (e.qa || []).map((x, n) => '<div class="ccqa" data-t="' + esc(x.t) + '"><div class="qhd"><span class="qn">Q' + (n + 1) + '</span><span class="tp">' + esc(x.t) + '</span></div>' +
        '<div class="turn"><span class="tag q">질문</span><div class="tx">' + ccTx(x.q) + '</div></div>' +
        '<div class="turn"><span class="tag a">답변</span><div class="tx">' + ccAns(x) + '</div></div></div>').join('');
};
/* 콘퍼런스(12/28) — 출처 링크를 정리마다 붙여 둔다. */
function confHtml(j) {
  const evs = (j.events || []).slice().sort((a, b) => a.date < b.date ? 1 : -1);
  if (!evs.length) return '<p class="dim">정리된 콘퍼런스가 없습니다.</p>';
  // 분기별로 쌓는다 — 열린 날의 달력 분기(실적 콜의 분기 단추와 같은 모양). 한 분기에 여러 건이면 최신부터 이어 붙인다.
  const qs = []; evs.forEach(e => { const q = Math.ceil(+e.date.slice(5, 7) / 3) + 'Q' + e.date.slice(2, 4); if (!qs.length || qs[qs.length - 1].q !== q) qs.push({ q, l: [] }); qs[qs.length - 1].l.push(e); });
  return '<div class="ccevt">' + qs.map((g, i) => '<button type="button" data-ev="' + g.q + '"' + (i ? '' : ' class="on"') + '>' + g.q + '</button>').join('') + '</div>' +
    qs.map((g, i) => '<div class="ccevp" data-ev="' + g.q + '"' + (i ? ' hidden' : '') + '>' + g.l.map(e => '<div class="ccone"><div class="finhead">' + esc(e.conf) + ' · ' + esc(e.date.replace(/-/g, '/')) + '</div>' +
      ccQuo(Object.assign({}, e, { q: g.q })) + ccCore(e.core) + ccQas(e) +
      '<div class="ccsrc"><b>출처</b> · ' + esc(e.title) + ' · <a href="https://equibles.com" target="_blank" rel="noopener">Data by Equibles</a>AI 가 한글로 정리했습니다</div></div>').join('') + '</div>').join('');
}
function ccHtml(k, j) {
  const evs = (j.events || []).slice().sort((a, b) => qkey(b.q) - qkey(a.q));
  if (!evs.length) return '<p class="dim">정리된 설명회가 없습니다.</p>';
  const byQ = {}; evs.forEach(e => { byQ[e.q] = e; });
  const fin = D.fin && D.fin[k] && D.fin[k].points || [];
  let last = evs[0].q;
  if (fin.length && qkey(fin[fin.length - 1][0]) > qkey(last)) last = fin[fin.length - 1][0];
  const oldest = evs[evs.length - 1].q;
  const cols = ccQs(last, 5).filter(q => qkey(q) >= qkey(oldest));
  // 줄(주제): 최신 설명회의 주제부터, 그다음 두 번 이상 나온 주제 — 다섯 줄까지
  const seen = [], cnt = {};
  evs.forEach(e => (e.tone || []).forEach(t => { cnt[t.theme] = (cnt[t.theme] || 0) + 1; }));
  (evs[0].tone || []).forEach(t => { if (!seen.includes(t.theme)) seen.push(t.theme); });
  Object.keys(cnt).filter(t => cnt[t] > 1 && !seen.includes(t)).forEach(t => seen.push(t));
  const rows = seen.slice(0, 5);
  let h = '';
  if (rows.length) {
    h += '<div class="finhead">분기별 톤 변화</div>' +
      '<div class="cclg"><span><i style="background:#5B9BD5"></i>자신 있음</span><span><i style="background:#35597a"></i>중립</span><span><i style="background:#1d2c3a"></i>자신 없음</span></div>' +
      '<table class="cctone"><thead><tr><th></th>' + cols.map((q, i) => {
        const e = byQ[q];
        return '<th><span class="q">' + q + (i === cols.length - 1 && e ? '<span class="now">이번</span>' : '') + '</span><span class="d">' +
          (e && e.date ? esc(e.date.slice(2, 7).replace('-', '/')) + ' 발표' : '') + '</span></th>';
      }).join('') + '</tr></thead><tbody>' + rows.map((th, ri) => '<tr data-th="' + esc(th) + '"' + (ri ? '' : ' class="on"') + '><th class="rn">' + esc(th) + '</th>' + cols.map(q => {
        const e = byQ[q];
        if (!e) return '<td class="tx">자료 없음</td>';
        const t = (e.tone || []).find(x => x.theme === th);
        if (!t) return '<td class="tx">언급 없음</td>';
        return '<td class="t' + t.lv + '">' + CCLV[t.lv] + '</td>';
      }).join('') + '</tr>').join('') + '</tbody></table>' +
      // 칸에는 톤만, 문장은 아래에 — 칸에 문장을 넣으니 글씨가 칸 밖으로 넘쳤다(12/12 회원님 "글씨가 튀어나가고")
      rows.map((th, ri) => '<div class="cctl" data-th="' + esc(th) + '"' + (ri ? ' hidden' : '') + '><div class="hd">' + esc(th) + '</div>' +
        cols.slice().reverse().map(q => {
          const e = byQ[q];
          if (!e) return '';
          const t = (e.tone || []).find(x => x.theme === th);
          if (!t) return '<div class="it no"><span class="q">' + q + '</span><span class="lv">언급 없음</span><span class="s"></span></div>';
          return '<div class="it lk" data-ev="' + q + '" data-th="' + esc(th) + '"><span class="q">' + q + '</span><span class="lv t' + t.lv + '">' + CCLV[t.lv] + '</span><span class="s">' + esc(t.say) + '</span></div>';
        }).join('') + '</div>').join('');
    if (evs[0].shift) h += '<div class="ccflow"><b>가장 크게 바뀐 것.</b> ' + esc(evs[0].shift) + '</div>';
  }
  h += '<div class="finhead">설명회별 질의응답</div><div class="ccevt">' +
    evs.map((e, i) => '<button type="button" data-ev="' + e.q + '"' + (i ? '' : ' class="on"') + '>' + e.q + '</button>').join('') + '</div>';
  evs.forEach((e, i) => {
    h += '<div class="ccevp" data-ev="' + e.q + '"' + (i ? ' hidden' : '') + '>' +
      '<div class="finhead">' + e.q + ' 실적' + (e.date ? ' · ' + esc(e.date.replace(/-/g, '/')) + ' 설명회' : '') + '</div>' +
      ccQuo(e) + ccCore(e.core) +
      ccQas(e) +
      // 출처 이름(srcl)과 출처 종류(srcnote) — 한국은 컨콜 원문이 없으면 증권사 리포트·기사로 채운다(12/12 회원님). 원문이 아님을 숨기지 않는다.
      '<div class="ccsrc"><b>출처</b> · ' + (e.srcnote ? '<span style="color:#f0a030">' + esc(e.srcnote) + '</span> · ' : '') +
      (e.src || []).filter(u => /^https?:\/\//.test(u)).map((u, n) =>
        '<a href="' + esc(u) + '" target="_blank" rel="noopener">' + esc((e.srcl || [])[n] || ('질의응답 원문' + ((e.src || []).length > 1 ? ' ' + (n + 1) : ''))) + ' ↗</a>').join(' ') +
      ((e.srcl || []).length > (e.src || []).filter(u => /^https?:\/\//.test(u)).length ? ' ' + e.srcl.slice((e.src || []).filter(u => /^https?:\/\//.test(u)).length).map(esc).join(' · ') : '') +
      ' · AI 가 한글로 정리했습니다</div></div>';
  });
  return h;
}
document.addEventListener('click', ev => {
  const t = ev.target.closest('#mdTabs button, #mdCC .ccmode button, #mdCC .ccevt button, #mdCC .ccchips button, #mdCC .cctone tbody tr, #mdCC .cctl .lk, #mdCC .ccquo .qc[data-n]');
  if (!t) return;
  if (t.closest('#mdTabs')) return ccTab(t.dataset.p);
  if (t.closest('.ccmode')) { CC.m = t.dataset.m; return ccLoad(); }
  const cc = document.getElementById('mdCC');
  const show = q => {
    cc.querySelectorAll('.ccevt button').forEach(b => b.classList.toggle('on', b.dataset.ev === q));
    cc.querySelectorAll('.ccevp').forEach(p => { p.hidden = p.dataset.ev !== q; });
    return cc.querySelector('.ccevp[data-ev="' + q + '"]');
  };
  if (t.closest('.ccevt')) return void show(t.dataset.ev);
  if (t.matches('.cctone tbody tr')) {          // 줄(주제)을 누르면 그 주제의 분기별 문장
    cc.querySelectorAll('.cctone tbody tr').forEach(r => r.classList.toggle('on', r === t));
    cc.querySelectorAll('.cctl').forEach(d => { d.hidden = d.dataset.th !== t.dataset.th; });
    return;
  }
  if (t.closest('.ccchips')) {
    const box = t.closest('.ccchips');
    box.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === t));
    box.parentNode.querySelectorAll('.ccqa').forEach(q => { q.hidden = !!t.dataset.f && q.dataset.t !== t.dataset.f; });
    return;
  }
  const p = t.closest('.ccone') || show(t.dataset.ev);      // 콘퍼런스는 한 분기에 여러 건 — 누른 그 건 안에서 찾는다
  if (!p) return;
  const all = p.querySelector('.ccchips button'); if (all) all.click();
  const th = t.dataset.th || '';
  const hit = (t.dataset.n && p.querySelectorAll('.ccqa')[+t.dataset.n - 1]) ||
    th && [...p.querySelectorAll('.ccqa')].find(q => q.dataset.t === th || q.textContent.includes(th)) || p;
  hit.scrollIntoView({ behavior: 'smooth', block: 'start' });
  hit.classList.add('flash'); setTimeout(() => hit.classList.remove('flash'), 1600);
});

/* ── 실적 시계열 ──────────────────────────────────────────────
   매출 막대 + 영업이익률 선 + YoY. 수치는 SEC 가 받은 공식 재무제표다.
   미국 국내 기업만 분기가 있다 — 외국 기업(SEA·알리바바 등)은 SEC 에 연 1회만
   내므로 연간 막대가 나온다. 없는 분기를 지어내지 않고 그렇게 적는다. */
/* 통화별 자릿수. 엔·원은 자릿수가 커서 달러와 같은 눈금을 쓰면 못 읽는다.
   환산하지 않고 원래 통화 그대로 적는다 — 몇 년치를 오늘 환율로 환산하면
   매출 추세가 아니라 환율 추세가 된다. */
const CUR = {
  USD: '달러', JPY: '엔', HKD: '홍콩달러', CNY: '위안', EUR: '유로',
  GBP: '파운드', CHF: '스위스프랑', CAD: '캐나다달러', AUD: '호주달러',
  DKK: '덴마크크로네', SEK: '스웨덴크로나', NOK: '노르웨이크로네',
  BRL: '헤알', INR: '루피', KRW: '원', TWD: '대만달러', SGD: '싱가포르달러',
  MXN: '페소', ZAR: '란드', ILS: '셰켈', THB: '바트', IDR: '루피아',
};
/* 자릿수 눈금. 엔·원·위안은 억/조로 끊어야 읽히고, 달러·파운드는 B/M 이 익숙하다.
   모르는 통화는 달러식으로 끊고 통화 이름만 원문 그대로 적는다 — 지어내지 않는다. */
const CUR_BIG = { JPY: 1, KRW: 1, CNY: 1, TWD: 1, INR: 1, IDR: 1 };
const STEP_BIG = [[1e12, '조'], [1e8, '억'], [1e4, '만']];
const STEP_SM = [[1e9, 'B'], [1e6, 'M']];   // K(천)는 안 쓴다(회원님 12/17) — 100만 아래는 0.45M 처럼
function curOf(code) {
  const c = code || 'USD';
  return { ko: CUR[c] || c, steps: CUR_BIG[c] ? STEP_BIG : STEP_SM };
}
/* **무엇을 파는 회사인가.** 업종 이름만으로는 안 보인다 — 'ONEOK 에너지'라고
   적어봐야 뭘 파는지 모른다. 한국어 설명이 있으면 그걸 쓰고, 아직 안 쓴 종목은
   받아온 원문을 그대로 보인다. 원문은 영어·일본어라 「원문」이라고 적어 둔다. */
/* **EPS 서프라이즈 — 컨센서스 대비 몇 % 웃돌았나/밑돌았나만**(회원님 11/03: "EPS 가 얼마인지는 안 궁금하다").
   Zacks 이력(D.sur, 지난 발표 전부)이 있으면 그것, 없으면 나스닥 최근 네 분기(f.eps.done). 웃돌면 빨강 위로, 밑돌면 파랑 아래로. */
function surpChart(key, f) {
  let rows = ((D.sur || {})[key] || []).map(r => [r[0], r[1]]);
  if (!rows.length && f && f.eps && f.eps.done) {
    rows = f.eps.done.map(x => { const a = num(x.actual), c = num(x.consensus);
      const m = epsKey(x.period); return (a == null || !c || !m) ? null : [m.replace(/-(\d)$/, '-0$1'), (a - c) / Math.abs(c) * 100]; }).filter(Boolean);
  }
  rows = rows.filter(r => r[0] >= '2017-10').slice(-36);
  if (rows.length < 2) return '';
  const lab = p => { const y = +p.slice(0, 4), m = +p.slice(5, 7); return Math.ceil(m / 3) + 'Q' + String(y % 100).padStart(2, '0'); };
  const n = rows.length, W = Math.max(820, n * 28), L = 58, R = 30, H = 230, T = 30, B = 56;
  const step = (W - L - R) / n, cx = i => L + step * (i + 0.5);
  const vals = rows.map(r => r[1]);
  const cap = Math.max(5, Math.min(50, Math.max(...vals.map(Math.abs))));       // ±50% 넘는 칸은 끝에 붙이고 숫자는 그대로
  const mid = T + (H - T - B) / 2, half = (H - T - B) / 2, y = v => mid - half * Math.max(-1, Math.min(1, v / cap));
  let s = '<line class="fzero" x1="' + L + '" y1="' + mid + '" x2="' + (W - R) + '" y2="' + mid + '"/>' +
    '<text class="fx" x="' + (L - 8) + '" y="' + (mid + 5) + '" text-anchor="end" style="font-size:15px">0%</text>';
  rows.forEach((r, i) => {
    const v = r[1], up = v >= 0, c = up ? '#ff5b5b' : '#4ea3ff', x = cx(i), yy = y(v), bw = Math.min(step * 0.62, 22);
    s += '<rect x="' + (x - bw / 2).toFixed(1) + '" y="' + Math.min(yy, mid).toFixed(1) + '" width="' + bw.toFixed(1) +
      '" height="' + Math.max(1, Math.abs(yy - mid)).toFixed(1) + '" style="fill:' + c + '"/>' +
      '<text class="vn" x="' + x.toFixed(1) + '" y="' + (up ? yy - 6 : yy + 15).toFixed(1) + '" text-anchor="middle" style="font-size:16px;font-weight:800;fill:' +
      c + '">' + (up ? '+' : '') + (Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(1)) + '</text>';
    const q = lab(r[0]);
    if (i > 0 && /^1Q/.test(q)) s += '<line x1="' + (x - step / 2).toFixed(1) + '" y1="' + (H - B + 3) + '" x2="' + (x - step / 2).toFixed(1) + '" y2="' + (H - 2) + '" style="stroke:rgba(255,255,255,.22)"/>';
    s += '<text class="fx' + (i === n - 1 ? ' now' : '') + '" transform="translate(' + (x + 4).toFixed(1) + ',' + (H - B + 8) + ') rotate(-90)" text-anchor="end" style="font-size:15px">' + q + '</text>';
  });
  const beat = vals.filter(v => v > 0).length;
  return '<div class="finwrap"><div class="finhead">EPS 서프라이즈 <span class="dim">(컨센서스 대비 % · 웃돈 분기 ' + beat + '/' + n + ')</span></div>' +
    '<div class="finbox"><svg viewBox="0 0 ' + W + ' ' + H + '" class="finsvg">' + s + '</svg></div></div>';
}
function bizLine(m, code) {
  const key = m + ':' + code;
  const ko = D.descKo && D.descKo[key];
  if (ko) return '<p class="biz">' + esc(ko) + '</p>';
  const raw = D.desc && D.desc[key];
  if (!raw) return '';
  return '<p class="biz raw"><span class="tagx">원문</span>' + esc(raw) + '</p>';
}

/* **연간 표 — 증권사 화면의 그 표.** 회원님이 "실적 볼 때 이런 것도 중시한다"며
   직전년도 실적 · 당해 · 차기 · 차차기 매출·영업이익·순이익과 PER·PBR·PSR 을
   원화 억원으로 달라고 하셨다. 무료 컨센서스(S&P Global, stockanalysis)가 주는
   만큼만 채우고 나머지는 「—」 로 둔다 — 지어 넣지 않는다.
   PER·PSR 은 지금 시총을 그 해 순이익·매출로 나눈 것이고, PBR 은 지금 자본으로
   한 번만 적는다(앞날 자본 추정은 없다). 차기 순이익은 차기 EPS × 올해 주식수. */
function fcstTable(m, code) {
  let F = D.ann && D.ann[m + ':' + code];
  if (!F) return '';
  // 실시간 주가가 왔으면 시총(F.m)을 그걸로 — PER·PSR·위 시총 상자가 상세창 위 시총과 같은 값이 된다.
  const LV = liveCap(m + ':' + code);
  if (LV) F = Object.assign({}, F, { m: LV.local });
  const [a, b] = [F.y[0], F.y[1]];
  const yr = d => d ? +d.slice(0, 4) : null;
  // 주식 수 = 시총 ÷ 주가(없으면 당해 순이익 ÷ EPS). 앞날 순이익은 EPS × 주식 수.
  const shares = F.p ? F.m / F.p : (b && b[3] && b[4] ? b[3] / b[4] : null);
  const cols = [
    { name: '직전년도', end: a[0], rev: a[1], opi: a[2], ni: a[3] },
    { name: '당해년도', end: b ? b[0] : null, rev: b && b[1], opi: b && b[2], ni: b && b[3] },
    { name: '차기년도', end: null, rev: F.n[0], opi: null, eps: F.n[1] },
    { name: '차차기년도', end: null, rev: null, opi: null, eps: null },
  ];
  // 차기·차차기 결산일은 당해 결산일에서 한 해씩 민다.
  const base = cols[1].end || cols[0].end;
  [2, 3].forEach((i, j) => {
    const y = yr(base) + (cols[1].end ? j + 1 : j + 2);
    cols[i].end = y + base.slice(4);
    // 나스닥 연간 EPS 중 결산월이 ±1달 안에 드는 것.
    const mo = d => +d.slice(0, 4) * 12 + +d.slice(5, 7);
    const q = (F.q || []).find(x => Math.abs(mo(x[0]) - mo(cols[i].end)) <= 1);
    if (cols[i].eps == null && q) cols[i].eps = q[1];
    cols[i].ni = cols[i].eps != null && shares ? cols[i].eps * shares : null;
  });
  // 일본: 당해 칸이 비면 회사 통기 예상(결산단신 공시)으로 메운다 — 결산기가 같을 때만.
  const G = m === 'jp' && D.fcst && D.fcst['jp:' + code];
  if (G && cols[1].end && G.end && G.end.slice(0, 7) === cols[1].end.slice(0, 7)) {
    if (cols[1].rev == null && G.rev) cols[1].rev = G.rev;
    if (cols[1].opi == null && G.opi != null) cols[1].opi = G.opi;
    if (cols[1].ni == null && G.ni != null) cols[1].ni = G.ni;
  }
  // Business Insider 추정이 있으면 그 해 칸을 채운다(차기·차차기는 통째로, 당해는 빈 곳만).
  (F.b || []).forEach(x => {
    const c = cols.find(c => c.end && yr(c.end) === x[0]);
    if (!c || c === cols[0]) return;
    if (c === cols[1]) {
      if (c.opi == null) c.opi = x[2];
      return;
    }
    if (x[1] != null) c.rev = x[1];
    if (x[2] != null) c.opi = x[2];
    if (x[3] != null) c.ni = x[3];
  });
  const won = v => (v == null || !isFinite(v)) ? null : Math.round(v * F.k / 1e8).toLocaleString();
  const ratio = (num, den) => (!den || den <= 0) ? (den < 0 ? '적자' : null) : (num / den).toFixed(1);
  // 당해년도 칸에 하이라이트.
  const cell = (v, i) => '<td class="' + (v == null ? 'na' : '') + (i === 1 ? ' cur' : '') + '">' +
    (v == null ? '—' : v) + '</td>';
  const row = (lab, f, cls) => '<tr' + (cls ? ' class="' + cls + '"' : '') + '><th>' + lab + '</th>' +
    cols.map((c, i) => cell(f(c, i), i)).join('') + '</tr>';
  const ym = d => d ? d.slice(2, 4) + '.' + d.slice(5, 7) : '';
  // 시가총액 — 원화로 옮겨 1조 원 밑은 「억 원」, 위는 「조 원」(회원님 10/29: 오른쪽 위, 잘 보이게).
  // 실시간이 없으면 상세창 위와 **같은 시총**(캘린더 줄의 것, 그날 환율)을 쓴다 — 두 곳이 다른 숫자를 말하지 않게.
  const rowCap = (rowOfKey(m + ':' + code) || [])[11];
  const capW = LV ? LV.krw : rowCap ? rowCap * 1e9 * D.usdKrw : F.m * F.k;
  const capTxt = !capW ? '' : capW >= 1e12
    ? (capW / 1e12).toFixed(capW >= 1e14 ? 0 : 1).replace(/\.0$/, '') + '조 원'
    : Math.round(capW / 1e8).toLocaleString() + '억 원';
  return '<div class="fcbox">' + (capTxt ? '<div class="fccap"><span class="capbox">시가총액<b>' + capTxt + '</b></span></div>' : '') +
    '<div class="fcwrap"><table class="fctab">' +
    '<thead><tr><th>' + (m === 'kr' ? '단위: 억 원' : '단위: 억 원 환산') + '</th>' +
      cols.map((c, i) => '<th class="' + (i === 1 ? 'cur' : i ? 'est' : 'pst') + '"><b>' + c.name + '</b><small>' +
        ym(c.end) + '</small></th>').join('') + '</tr></thead><tbody>' +
    row('매출', c => won(c.rev)) +
    row('영업이익', c => won(c.opi)) +
    row('순이익', c => won(c.ni)) +
    row('PER', c => c.ni == null ? null : ratio(F.m * F.k, c.ni * F.k), 'gap per') +
    row('PBR', (c, i) => i === 0 && F.e ? ratio(F.m, F.e) : null) +
    row('PSR', c => c.rev == null ? null : ratio(F.m, c.rev)) +
    '</tbody></table></div></div>';
}

/* **주요 주주 표(회원님 12/13 — docs/intent/shareholders.md).** 연간 표 오른쪽 빈자리에 「실제 주인이 누구인가」.
   창업주 본인·일가·그들의 자산관리회사·재단은 「〈창업주〉 일가」 한 줄로 묶었다(12/14 회원님 "누군지도 알려줘" — 이름은 n, 묶음 구성은 m 을 마우스를 올리면). 확신 없는 것은 안 묶음.
   막대 = 지분율(가장 큰 주주 기준 길이), 오른쪽 = 직전 보고서 대비 지분율 차(소수 하나, % 로 · 오름 빨강·내림 파랑), 처음 오른 주주는 「신규」.
   자료가 없는 회사는 표를 띄우지 않는다 — 지어 넣지 않는다. */
// 창업자 줄 구성 말풍선 — 마우스를 올리거나(PC) 누르면(폰) 뜬다(12/14 회원님 "마우스 올려도 팝업이 안 떠" — title 은 늦고 폰에선 안 떴다)
(function () {
  let tip = null;
  const show = th => {
    if (!tip) { tip = document.createElement('div'); tip.className = 'hdtip'; document.body.appendChild(tip); }
    const m = th.dataset.m;   // 구성원마다 지분율이 있으면 [{n,p}](12/14 회원님 "각각 몇 퍼 갖고 있는지도"), 없으면 ' · ' 로 이은 이름
    const pf = p => p >= 9.95 ? Math.round(p) + '%' : p.toFixed(1) + '%';
    tip.innerHTML = '<b>' + esc(th.textContent) + '</b>' + (m[0] === '['
      ? '<table>' + JSON.parse(m).map(x => '<tr><td>' + esc(x.n) + '</td><td>' + (x.lt1 ? '1% 미만' : x.p == null ? '' : x.p > 0 && x.p < 0.05 ? '&lt;0.1%' : pf(x.p)) + '</td></tr>').join('') + '</table>'
      : m.split(' · ').map(x => '<div>' + esc(x) + '</div>').join(''));
    const b = th.getBoundingClientRect();
    tip.style.display = 'block';
    const w = tip.offsetWidth;
    tip.style.left = Math.max(8, Math.min(b.left, innerWidth - w - 8)) + 'px';
    tip.style.top = (b.bottom + 6) + 'px';
  };
  const hide = () => { if (tip) tip.style.display = 'none'; };
  document.addEventListener('mouseover', e => { const th = e.target.closest && e.target.closest('th.hdm'); th ? show(th) : hide(); });
  document.addEventListener('click', e => { const th = e.target.closest && e.target.closest('th.hdm'); if (th) show(th); });
  document.addEventListener('scroll', hide, true);
})();
function holdersBox(key) {
  const H = D.holders && D.holders[key];
  if (!H || !H.rows || !H.rows.length) return '';
  const mx = Math.max(...H.rows.map(r => r.p || 0)) || 1;
  const ym = d => d ? d.slice(2, 4) + '.' + d.slice(5, 7) : '';
  const dl = r => r.new ? '<td class="hdd nw">신규</td>'
    : r.d == null ? '<td class="hdd na">—</td>'
    : Math.abs(r.d) < 0.05 ? '<td class="hdd na">0.0%</td>'
    : '<td class="hdd ' + (r.d > 0 ? 'up' : 'dn') + '">' + (r.d > 0 ? '▲' : '▼') + Math.abs(r.d).toFixed(1) + '%</td>';
  const pf = p => p >= 9.95 ? Math.round(p) + '%' : p.toFixed(1) + '%';   // 두 자리는 소수점 없이, 한 자리만 소수 하나(12/14)
  const rows = H.rows.map(r => '<tr' + (r.f ? ' class="hdf"' : '') + '><th' + (r.mm || r.m ? ' class="hdm" data-m="' + esc(r.mm ? JSON.stringify(r.mm) : r.m) + '"' : ' title="' + esc(r.n) + '"') + '>' + esc(r.n) +
    (r.v != null ? '<small>의결권 ' + Math.round(r.v) + '%</small>' : '') + '</th>' +
    '<td class="hdb"><span><span class="hdbar"><i style="width:' + (100 * (r.p || 0) / mx).toFixed(1) + '%"></i></span>' +
    '<b>' + pf(r.p || 0) + '</b></span></td>' + dl(r) + '</tr>').join('');
  // **경영진 합계**(회원님 12/14 "경영진이 지분을 좀 갖고 있는지가 주요 포인트") — 맨 아래 따로 한 줄. 누가 몇 % 인지는 마우스를 올리면.
  // 창업주가 경영진이면 위 일가 줄과 겹친다(본인 명의만 셈). 자료 없는 회사는 줄을 안 띄운다.
  const G = H.mg, mgRow = !G || (G.p == null && !G.lt1) ? '' : '<tr class="hdmg"><th' + (G.mm && G.mm.length ? ' class="hdm" data-m="' + esc(JSON.stringify(G.mm)) + '"' : '') + '>경영진 합계</th>' +
    '<td class="hdb"><span><span class="hdbar"><i style="width:' + Math.min(100, 100 * (G.p || 0) / mx).toFixed(1) + '%"></i></span>' +
    '<b>' + (G.lt1 ? '&lt;1%' : G.p > 0 && G.p < 0.05 ? '&lt;0.1%' : pf(G.p)) + '</b></span></td><td class="hdd na">' + (G.n ? G.n + '명' : '') + '</td></tr>';
  return '<div class="hdbox"><div class="hdwrap"><table class="hdtab"><colgroup><col class="c1"><col class="c2"><col class="c3"></colgroup><thead><tr><th>주요 주주</th><th>지분율</th><th>' +
    (H.prev ? '전년 대비' : '변화') + '</th></tr></thead><tbody>' + rows + mgRow + '</tbody></table></div>' +
    '<div class="hdnote">' + [H.asof ? ym(H.asof) + ' 기준' : '', H.prev ? '전년 ' + ym(H.prev) + ' 대비' : ''].filter(Boolean).join(' · ') + '</div></div>';
}

// ── 주가 차트(회원님 11/01) — 연간 표와 실적 차트 사이. 상세창을 열 때 그 회사 것만 서버(/api/px)에서 받는다.
// 기간 버튼(YTD~10년) · 실적 발표일 점선과 「실적 발표 후 주가 반응」 · 끌면 그 구간 수익률.
// 반응 셈: 장후 = 발표일 종가→다음 거래일 종가, 장전 = 전날→발표일, 장중 = 전날→다음 거래일(이틀).
const PX = {};
let PXLOG = !!ES_KEEP.pxlog;
function pxSlot(key) {
  if (!RT) return '';
  setTimeout(() => pxFill(key), 0);
  return '<div class="pxslot finwrap" data-key="' + key + '"></div>';
}
const PXQ = {};                                  // 받는 중인 주가
function pxFill(key) {
  const at = () => document.querySelector('.pxslot[data-key="' + key + '"]'), go = () => { const el = at(); if (el) el.innerHTML = pxRender(key); };
  if (!at() || at().firstChild || PXQ[key]) return;      // 같은 창을 다시 그릴 때 이미 있는 그림은 그대로 둔다
  if (PX[key] && PX[key].pts) return go();
  PXQ[key] = 1;
  const no = () => { const el = at(); if (el) el.remove(); };
  fetch(RT + '/api/px?key=' + encodeURIComponent(key)).finally(() => { delete PXQ[key]; }).then(r => r.json()).then(j => {
    if (!j || !(j.pts || []).length) { no(); return; }
    PX[key] = { pts: j.pts, ev: j.ev || [], cur: j.cur || '', range: '1년', sel: null };
    go();
  }).catch(no);
}
const fmtP = v => v === 0 ? '0' : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1);
function niceStep(x) { const p = Math.pow(10, Math.floor(Math.log10(x || 1))); for (const m of [1, 2, 2.5, 5, 10]) if (p * m >= x) return p * m; return p * 10; }
function pxRender(key) {
  const S = PX[key], all = S.pts, last = all[all.length - 1][0];
  const dOf = s => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / 864e5;
  const days = { '1년': 365, '2년': 730, '3년': 1095, '5년': 1826, '10년': 3653 }[S.range];
  const from = S.range === 'YTD' ? last.slice(0, 4) + '-01-01' : new Date((dOf(last) - days) * 864e5).toISOString().slice(0, 10);
  let pts = all.filter(p => p[0] >= from);
  if (days > 1100) pts = pts.filter((p, i) => i % 5 === 0 || i === pts.length - 1);        // 3년 넘으면 주 단위로 솎는다
  const n = pts.length;
  if (n < 2) return '';
  // **캔들(봉)** — 회원님 11/03 "주봉으로". 서버가 [날짜, 종가, 시, 고, 저, 거래량] 을 주면 봉으로, 종가뿐이면 예전 선으로.
  // 봉 단위는 기간이 정한다: YTD·1년 일봉 · 2·3년 주봉 · 5·10년 월봉. 아래 띠는 거래량.
  const ohlc = (all[0] || []).length >= 6;
  const unit = !ohlc ? '' : (S.range === 'YTD' || S.range === '1년') ? 'd' : (days <= 1100 ? 'w' : 'm');
  const bars = [];
  if (ohlc) {
    let cur = null;
    all.filter(p => p[0] >= from).forEach(p => {
      const d = p[0], k = unit === 'd' ? d : unit === 'm' ? d.slice(0, 7)
        : new Date((dOf(d) - (new Date(d + 'T00:00:00Z').getUTCDay() + 6) % 7) * 864e5).toISOString().slice(0, 10);
      if (!cur || cur.k !== k) { cur = { k, d0: d, d1: d, o: p[2], h: p[3], l: p[4], c: p[1], v: p[5] || 0 }; bars.push(cur); }
      else { cur.d1 = d; cur.h = Math.max(cur.h, p[3]); cur.l = Math.min(cur.l, p[4]); cur.c = p[1]; cur.v += p[5] || 0; }
    });
  }
  const VOL = ohlc ? 64 : 0;
  let L = 62, R = 66;
  const W = 960, H = 380 + VOL, T = 86, B = 34, BASE = H - B - VOL;
  const vs = ohlc ? bars.flatMap(b => [b.h, b.l]) : pts.map(p => p[1]);
  let lo = Math.min(...vs), hi = Math.max(...vs);
  // **로그 눈금**(회원님 12/13 "예전 주가가 잘 안 보인다") — 몇 배 오른 회사도 옛 구간의 오르내림이 보이게. 같은 비율은 같은 높이.
  const lg = PXLOG && lo > 0;
  let ty, ticks = [];
  if (lg) {
    const a = Math.log(lo * 0.96), b = Math.log(hi * 1.03);
    ty = v => BASE - (BASE - T) * (Math.log(Math.max(v, 1e-9)) - a) / (b - a);
    const lo2 = Math.exp(a), hi2 = Math.exp(b);
    for (const ms of [[1, 2, 5], [1, 1.5, 2, 3, 5, 7], [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9]]) {
      ticks = [];
      for (let k = Math.floor(Math.log10(lo2)) - 1; k <= Math.ceil(Math.log10(hi2)); k++)
        ms.forEach(m => { const v = +(m * Math.pow(10, k)).toPrecision(6); if (v >= lo2 && v <= hi2) ticks.push(v); });
      if (ticks.length >= 4) break;
    }
  } else {
    const sp = (hi - lo) || hi * 0.1 || 1; lo -= sp * 0.06; hi += sp * 0.04;
    const st = niceStep((hi - lo) / 4); lo = Math.max(0, Math.floor(lo / st) * st); hi = Math.ceil(hi / st) * st;
    ty = v => BASE - (BASE - T) * (v - lo) / (hi - lo);
    for (let v = lo; v <= hi + 1e-9; v += st) ticks.push(v);
  }
  const d0 = dOf(pts[0][0]), d1 = dOf(pts[n - 1][0]);
  const tkP = v => Number.isInteger(v) ? v.toLocaleString() : fmtP(v);
  L = axL(L, ticks.map(tkP)); R = Math.max(R, Math.ceil(netEm(fmtP(pts[n - 1][1])) * 17 + 10));   // 오른쪽 끝 현재가도(141,600 → 141,60)
  const tx = s => L + (W - L - R) * (dOf(s) - d0) / ((d1 - d0) || 1);
  let s = '';
  for (const v of ticks)
    s += '<line class="fz" x1="' + L + '" y1="' + ty(v).toFixed(1) + '" x2="' + (W - R) + '" y2="' + ty(v).toFixed(1) + '"/>' +
      '<text class="fx" x="' + (L - 8) + '" y="' + (ty(v) + 5).toFixed(1) + '" text-anchor="end" style="font-size:15px">' + tkP(v) + '</text>';
  // 아래 이름 — 1년 남짓이면 달마다(1월은 「26년 1월」), 길면 해마다. 해가 바뀌는 자리에 이름 줄에만 칸막이.
  const long = d1 - d0 > 400, every = (d1 - d0) > 200 ? 2 : 1;
  let prev = '';
  pts.forEach(p => {
    const y = +p[0].slice(0, 4), m = +p[0].slice(5, 7), k = long ? String(y) : p[0].slice(0, 7);
    if (k === prev) return;
    if (prev && (long || (m - 1) % every === 0 || m === 1)) {
      const x = tx(p[0]);
      if (m === 1) s += '<line x1="' + x.toFixed(1) + '" y1="' + (BASE + 3) + '" x2="' + x.toFixed(1) + '" y2="' + (H - 2) + '" style="stroke:rgba(255,255,255,.22)"/>';
      s += '<text class="fx" x="' + (x + (m === 1 ? 4 : 0)).toFixed(1) + '" y="' + (H - B + 22) + '" text-anchor="' + (m === 1 ? 'start' : 'middle') +
        '" style="font-size:15px' + (m === 1 ? ';font-weight:700' : '') + '">' + (long ? y : (m === 1 ? (y % 100) + '년 ' : '') + m + '월') + '</text>';
    }
    prev = k;
  });
  // 실적 발표일 — 점선 + 「실적 발표 후 주가 반응」
  const idx = d => { let a = 0, b = all.length - 1; while (a < b) { const c = (a + b) >> 1; if (all[c][0] < d) a = c + 1; else b = c; } return a; };
  const ev = S.ev.filter(e => e[0] >= pts[0][0] && e[0] <= last);
  const many = ev.length > 14;
  // 왼쪽 끝 날짜가 줄머리 「실적 발표일」을 덮었다(12/23 일본오라클 1년) — 글씨만 오른쪽으로 비키고, 다음 날짜에 닿으면 줄머리를 뺀다
  const evx = ev.map(e => tx(e[0])), HX = 112, evNear = ev.length && (!many || ev.length === 1) && evx[0] < HX;
  const evShift = evNear && (ev.length < 2 || evx[1] - HX > 58), evHead = !evNear || evShift;
  let rlab = '';
  ev.forEach((e, k) => {
    const i = idx(e[0]);                                   // 발표일과 같거나 바로 뒤 거래일
    if (i >= all.length) return;
    const same = all[i][0] === e[0];
    let a, b;
    if (e[1] === 'pre') { b = all[i]; a = all[i - 1]; }
    else if (e[1] === 'post') { a = same ? all[i] : all[i - 1]; b = same ? all[i + 1] : all[i]; }
    else { a = all[i - 1]; b = same ? all[i + 1] : all[i]; }
    if (!a || !b) return;
    const r = b[1] / a[1] - 1, x = tx(e[0]), lastEv = k === ev.length - 1;
    s += '<line x1="' + x.toFixed(1) + '" y1="' + (T - 8) + '" x2="' + x.toFixed(1) + '" y2="' + BASE + '" style="stroke:' +
      (lastEv ? '#ED7D31' : 'rgba(255,255,255,.28)') + ';stroke-dasharray:4 4;stroke-width:' + (lastEv ? 1.8 : 1.2) + '"/>';
    if (many && !lastEv) return;
    const lx = k === 0 && evShift ? HX : x;
    s += '<text class="fx' + (lastEv ? ' now' : '') + '" x="' + lx.toFixed(1) + '" y="' + (T - 34) + '" text-anchor="middle" style="font-size:15px;font-weight:700">' +
      (+e[0].slice(5, 7)) + '/' + e[0].slice(8, 10) + '</text>' +
      '<text class="vn" x="' + lx.toFixed(1) + '" y="' + (T - 14) + '" text-anchor="middle" style="font-size:17px;font-weight:800;fill:' +
      (r >= 0 ? '#ff6b6b' : '#5fb3ff') + '">' + (r >= 0 ? '+' : '') + (r * 100).toFixed(1) + '%</text>';
  });
  if (ohlc && bars.length) {
    const slot = (W - L - R) / bars.length, bw = Math.max(1, slot * 0.66), vmax = Math.max(...bars.map(b => b.v)) || 1;
    bars.forEach(b => {
      const x = (tx(b.d0) + tx(b.d1)) / 2, up = b.c >= b.o, c = up ? '#ff5b5b' : '#4ea3ff';
      s += '<line x1="' + x.toFixed(1) + '" y1="' + ty(b.h).toFixed(1) + '" x2="' + x.toFixed(1) + '" y2="' + ty(b.l).toFixed(1) + '" style="stroke:' + c + ';stroke-width:1"/>' +
        '<rect x="' + (x - bw / 2).toFixed(1) + '" y="' + ty(Math.max(b.o, b.c)).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' +
        Math.max(1, Math.abs(ty(b.o) - ty(b.c))).toFixed(1) + '" style="fill:' + c + '"/>' +
        '<rect x="' + (x - bw / 2).toFixed(1) + '" y="' + (H - B - VOL * b.v / vmax).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' +
        (VOL * b.v / vmax).toFixed(1) + '" style="fill:' + c + ';opacity:.45"/>';
    });
  } else {
    const d = pts.map((p, i) => (i ? 'L' : 'M') + tx(p[0]).toFixed(1) + ',' + ty(p[1]).toFixed(1)).join('');
    s += '<path d="' + d + 'L' + tx(pts[n - 1][0]).toFixed(1) + ',' + BASE + 'L' + L + ',' + BASE + 'Z" style="fill:rgba(91,155,213,.10)"/>' +
         '<path d="' + d + '" fill="none" style="stroke:#5B9BD5;stroke-width:2.2"/>';
  }
  const lp = pts[n - 1];
  s += '<circle cx="' + tx(lp[0]).toFixed(1) + '" cy="' + ty(lp[1]).toFixed(1) + '" r="4" style="fill:#FFCB05"/>' +
       '<text class="vn" x="' + (tx(lp[0]) + 8).toFixed(1) + '" y="' + (ty(lp[1]) + 5).toFixed(1) + '" style="font-size:17px;font-weight:800;fill:#FFCB05">' + fmtP(lp[1]) + '</text>';
  // 끌어서 고른 구간
  if (S.sel && S.sel[0] !== S.sel[1]) {
    const [i0, i1] = S.sel[0] < S.sel[1] ? S.sel : [S.sel[1], S.sel[0]];
    const a = pts[Math.max(0, i0)], b = pts[Math.min(n - 1, i1)], r = b[1] / a[1] - 1, x0 = tx(a[0]), x1 = tx(b[0]);
    const dd = q => q.slice(2, 4) + '.' + q.slice(5, 7) + '.' + q.slice(8, 10), c = r >= 0 ? '#ff6b6b' : '#5fb3ff';
    s += '<rect x="' + x0.toFixed(1) + '" y="' + T + '" width="' + (x1 - x0).toFixed(1) + '" height="' + (BASE - T) + '" style="fill:rgba(255,255,255,.07)"/>' +
      [x0, x1].map(x => '<line x1="' + x.toFixed(1) + '" y1="' + T + '" x2="' + x.toFixed(1) + '" y2="' + BASE + '" style="stroke:rgba(255,255,255,.5);stroke-dasharray:2 3"/>').join('');
    const mx = Math.min(Math.max((x0 + x1) / 2, L + 120), W - R - 120);
    s += '<rect x="' + (mx - 118) + '" y="' + (BASE - 34) + '" width="236" height="28" rx="6" style="fill:#1c2530;stroke:' + c + '"/>' +
      '<text x="' + mx + '" y="' + (BASE - 15) + '" text-anchor="middle" style="font-size:16px;font-weight:800;fill:' + c + '">' +
      (r >= 0 ? '+' : '') + (r * 100).toFixed(1) + '%  <tspan style="fill:#9fb0c0;font-weight:600;font-size:14px">' + dd(a[0]) + ' → ' + dd(b[0]) + '</tspan></text>';
  }
  if (ev.length && evHead) s += '<text class="fx now" x="4" y="' + (T - 34) + '" style="font-size:14px;font-weight:700">실적 발표일</text>' +   // 회원님 11/03 — 줄머리에 이름만
    '<text class="fx" x="4" y="' + (T - 14) + '" style="font-size:14px;font-weight:700">주가 반응</text>';
  S.view = { pts, tx, L, R, W };
  const r1 = pts[n - 1][1] / pts[0][1] - 1;
  const btn = ['YTD', '1년', '2년', '3년', '5년', '10년'].map(k => '<button class="pxb' + (k === S.range ? ' on' : '') + '" data-pxk="' + key + '" data-r="' + k + '">' + k + '</button>').join('') +
    '<button class="pxb pxlog' + (PXLOG ? ' on' : '') + '" data-pxk="' + key + '" data-r="log" title="로그 눈금 — 같은 비율은 같은 높이">로그</button>';
  return '<div class="finhead">주가 <span class="dim">(' + esc(S.cur) + ')</span><span class="pxret" style="color:' + (r1 >= 0 ? '#ff6b6b' : '#5fb3ff') + '">' +
    S.range + ' ' + (r1 >= 0 ? '+' : '') + (r1 * 100).toFixed(1) + '%</span><span class="pxbtns">' + btn + '</span></div>' +
    '<div class="finbox"><svg viewBox="0 0 ' + W + ' ' + H + '" class="finsvg pxsvg" data-pxk="' + key + '">' + s + '</svg></div>' +
    '<div class="finlegend">' + (ohlc ? '<span class="lg" style="--c:#ff5b5b">' + ({ d: '일봉', w: '주봉', m: '월봉' })[unit] + '</span>'
      : '<span class="lg" style="--c:#5B9BD5">종가</span>') + '</div>';      // 범례는 봉 단위만(회원님 11/03)
}
document.addEventListener('click', e => {
  const b = e.target.closest && e.target.closest('.pxb');
  if (!b) return;
  const S = PX[b.dataset.pxk]; if (!S) return;
  if (b.dataset.r === 'log') PXLOG = !PXLOG;
  else { S.range = b.dataset.r; S.sel = null; }
  const el = document.querySelector('.pxslot[data-key="' + b.dataset.pxk + '"]'); if (el) el.innerHTML = pxRender(b.dataset.pxk);
});
(() => {                                                   // 끌기 — 마우스·손가락 둘 다
  let drag = null;
  const at = (svg, ev) => {
    const S = PX[svg.dataset.pxk], V = S && S.view; if (!V) return null;
    const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) * V.W / r.width;
    let best = 0, bd = 1e9;
    V.pts.forEach((p, i) => { const dd = Math.abs(V.tx(p[0]) - x); if (dd < bd) { bd = dd; best = i; } });
    return best;
  };
  const redraw = k => { const el = document.querySelector('.pxslot[data-key="' + k + '"]'); if (el) el.innerHTML = pxRender(k); };
  document.addEventListener('pointerdown', e => {
    const svg = e.target.closest && e.target.closest('.pxsvg'); if (!svg) return;
    const i = at(svg, e); if (i == null) return;
    drag = svg.dataset.pxk; PX[drag].sel = [i, i]; e.preventDefault();
  });
  document.addEventListener('pointermove', e => {
    if (!drag) return;
    const svg = document.querySelector('.pxsvg[data-pxk="' + drag + '"]'); if (!svg) return;
    const i = at(svg, e); if (i == null || i === PX[drag].sel[1]) return;
    PX[drag].sel[1] = i; redraw(drag);
  });
  document.addEventListener('pointerup', () => { drag = null; });
})();
/* 상세창 그림을 위에서부터 한 덩어리씩 만든다 — 창은 첫 화면 몫(0 이 나올 때까지)만 먼저 그린다(mdPut · docs/notes/screen.md 「빨리 누르기」).
   덩어리 하나는 태그가 닫힌 글이어야 한다. */
const finBlock = (m, code) => [...finGen(m, code)].filter(Boolean).join('');
function* finGen(m, code) {
  const key = m + ':' + code;
  const f0 = D.fin[key];
  const MKT_CUR0 = { jp: 'JPY', hk: 'HKD', kr: 'KRW', eu: 'EUR' };
  const cur0 = (f0 && f0.cur) || MKT_CUR0[m] || 'USD';
  const f = usdFin(f0), sg = usdSeg(D.seg[key], cur0);
  GPM_AT = finGpm(key, f0);                 // 실적 차트 GPM 선(회원님 12/21) — GP 파일은 상세창을 열 때 받는다
  const hb = holdersBox(key), ft = fcstTable(m, code);
  yield bizLine(m, code);
  yield hb ? '<div class="fcrow">' + ft + hb + '</div>' : ft;
  yield pxSlot(key);
  const tools = finTools(cur0);
  // 실적 수치가 없어도 부문은 있을 수 있다. 그때 통화를 'USD' 로 박아 두면
  // 일본 회사의 엔화 막대에 '단위: bil USD' 라고 적히는 거짓말이 된다.
  const MKT_CUR = { jp: 'JPY', hk: 'HKD', kr: 'KRW' };
  SEG_AXIS = null; SEG_RG = null;
  if (!f) {
    yield sg
      ? tools + '<div class="finwrap">' + segChart(sg, sg.usd ? 'USD' : MKT_CUR[m] || 'USD') + sopChart(key, cur0) + '</div>'
      : '<p class="finnote">이 종목은 아직 실적 수치를 받지 않았습니다. ' +
        '시가총액 큰 종목부터 채우는 중입니다.</p>';
    return;
  }
  yield surpChart(key, f);                               // EPS 상자 대신 서프라이즈 막대(회원님 11/03)
  // 최신 분기를 SEC 10-Q 가 아니라 발표 당일 8-K 보도자료에서 읽었다면 그렇다고 적는다.
  if (false && f.prLast) {   // 회원님 12/12 "미니멀하게" — 8-K 안내 줄은 뺀다
    const p = f.prLast;
    yield '<p class="finnote prnote">⚡ 최신 분기(' + esc(p.end.slice(0, 7)) + ' 종료)는 ' +
      '<b>발표 당일 8-K 보도자료</b>에서 읽은 값입니다 · 전년 같은 분기가 SEC 공식 수치와 맞는지 대조함' +
      (p.eps != null ? ' · GAAP 희석 EPS <b>' + esc(String(p.eps)) + '</b>' : '') +
      (p.url ? ' · <a target="_blank" rel="noopener" href="' + esc(p.url) + '">원문 ↗</a>' : '') + '</p>';
  }
  // **연간 막대는 그리지 않는다.** 연간으로는 "이번 분기가 작년 같은 분기보다
  // 나아졌나"를 볼 수 없어서 애초에 보려던 그림이 아니다. 분기(또는 홍콩 반기)만 낸다.
  const pts = (f.points || []).filter(() => f.freq === 'Q' || f.freq === 'H');
  // 아래 사업부·지역·수주 그림이 실적 차트와 **같은 분기 칸**을 쓰게 축을 넘겨준다(회원님 11/02: "다 똑같은 형태").
  let rg = null, rgOpen = [false, false];
  FINRG_UI = null;
  if (pts.length >= 2) {
    // 기간은 엑셀처럼 끌어서 고른다(회원님 12/10) — 실적 비교 칸과 같은 막대. 아래 사업부·지역 그림도 같은 칸을 따른다.
    const L18 = pts.map(p => p[0]).filter(labFrom18).slice(-36), Q = L18.map(cmpQi).filter(v => v != null);
    if (Q.length >= 2) {
      const lo = Math.min(...Q), hi = Math.max(...Q);
      let a = cmpQi(FINRG.a), b = cmpQi(FINRG.b);
      if (FINRG.full || a == null || a < lo || a > hi) a = FINRG.full || a == null ? lo : Math.max(lo, Math.min(hi - 1, a));
      if (FINRG.full || b == null || b > hi || b < lo) b = hi;
      if (FINRG.w) { b = hi; a = Math.max(lo, hi - FINRG.w); }
      if (b - a < 1) a = Math.max(lo, b - 1);
      rg = [a, b];
      rgOpen = [a <= lo, b >= hi];
      // 위 기간 막대는 그리지 않는다(회원님 12/12 "미니멀하게") — 차트 밑 분기 글씨 줄을 긁어서 고른다(axHit)
      FINRG_UI = [lo, hi, a, b];
    }
  }
  SEG_AXIS = pts.length >= 2 ? pts.map(p => p[0]).filter(labFrom18).slice(-36)
    .filter(l => !rg || (cmpQi(l) != null && cmpQi(l) >= rg[0] && cmpQi(l) <= rg[1])) : null;
  // 기간을 안 좁혔으면(양 끝) 사업부 그림을 실적 첫 분기에서 자르지 않는다 — 사업부가 실적보다 옛 해까지 있으면 다 보이게
  // (12/17 타이거메드: 실적은 1Q19 부터, 사업부는 1H18 부터)
  // 다만 **끌어서 고른 기간**이면 고른 그대로 자른다 — 실적(1Q18~)보다 옛 분기가 있는 그림(메타 광고 1Q16~)에서 1Q18~3Q26 을 골라도
  // 실적 쪽 '전체'와 같다고 보고 안 잘랐다(회원님 12/23 "왜 드래그하면 확대가 안되냐").
  const sa = rg && !FINRG.full && !FINRG.w ? cmpQi(FINRG.a) : null, sb = sa != null ? cmpQi(FINRG.b) : null;
  SEG_RG = rg ? [sa != null && sa <= rg[0] ? sa : rgOpen[0] ? -1e9 : rg[0],
    sb != null && sb < FINRG_UI[0] ? sb : rgOpen[1] ? 1e9 : rg[1]] : null;
  yield tools;
  if (pts.length >= 2) { yield finChart(f, rg); yield 0; yield mgChart(f0); }      // 0 = 여기까지가 첫 화면
  // 반기에만 이익을 내는 유럽 회사 — 위는 분기 매출, 아래에 반기 매출·영업이익률을 따로(회원님 12/9 '분기 매출 + 반기 이익')
  if (f.half && (f.half.points || []).length >= 2)
    yield '<h4 class="finh">반기 매출 · 영업이익률 <span class="dim">(이익은 반기에만 발표)</span></h4>' + (GPM_AT = null, finChart(f.half));
  if (pts.length >= 2) {}
  else if (f.freq === 'A')
    yield '<p class="finnote">이 종목은 <b>분기 실적을 못 구했습니다.</b> ' +
            '연 1회만 공시하는 회사이거나 아직 분기 자료를 받지 못한 경우입니다. ' +
            '(연간 수치는 추세를 볼 수 없어 싣지 않습니다.)</p>';
  // 인수로 매출이 뛴 분기(미국 · SEC '사업 인수 지출' 확인 — 회원님 11/03 닥터페퍼)
  if (D.acq && D.acq[key]) yield '<p class="finnote">🔀 <b>인수로 매출이 뛴 분기</b> — ' + D.acq[key].map(a =>
    esc(a[0]) + ' (사업 인수 지출 약 ' + (a[1] >= 1e8 ? Math.round(a[1] / 1e8).toLocaleString() + '억' : Math.round(a[1] / 1e6) + '백만') + ' 달러)').join(' · ') +
    '. 이 분기 전년비에는 인수한 회사 매출이 들어 있습니다.</p>';
  else if (pts.length === 1) {
    const p = pts[0], U = curOf(f.cur);
    yield '<p class="finnote">받은 분기가 <b>' + esc(p[0]) + '</b> 하나뿐이라 ' +
            '추세를 그리지 못했습니다. (매출 ' + p[1].toLocaleString() + ' ' +
            esc(U.ko) + ')</p>';
  }
  // 사업부별은 매출·성장률 아래에 붙인다. 큰 그림을 먼저 보고 쪼개 보는 순서다.
  if (sg) yield segChart(sg, f.cur || 'USD');
  // 분기 사업부보다 옛 해를 반기로 길게(우시앱텍 1H18~ — 옛 분기 보고서엔 사업부 표가 없다, 12/17)
  if (sg && D.seg[key] && D.seg[key].h) { const sh = usdSeg(Object.assign({}, D.seg[key].h), cur0);
    const rg0 = SEG_RG; SEG_RG = null;                 // 위 기간 고르기(분기)에 안 묶는다 — 1H18 부터 다(12/17)
    if (sh) yield segChart(Object.assign(sh, { ax: '반기 사업부', marks: (sh.marks || []).filter(m => m[1]) }), f.cur || 'USD');
    SEG_RG = rg0; }
  yield sopChart(key, cur0, f.freq);                     // 사업부별 이익(누적 막대) · 이익률(꺾은선) — 회원님 12/24
  const sn = D.segNone && D.segNone[key];
  if (!sg && sn && sn.s) yield '<p class="finnote">이 회사는 <b>사업부를 나누지 않습니다</b> — 결산단신에 「単一セグメント」' +
    '(단일 사업부라 세그먼트 정보 생략)로 적혀 있어 사업부별 매출이 공시되지 않습니다.</p>';
  else if (!sg && sn && sn.d) yield '<p class="finnote">사업부별 매출 <b>공시 없음</b> — 원문(' + sn.d.map(esc).join(' · ') +
    ')에 사업부·지역 표가 없었습니다.</p>';
  // 지역별 매출 · 수주 — 사업부 그림과 같은 꼴(숫자 + YoY, 범례로 끄고 켬). 회원님 11/02.
  const gg = usdSeg(D.geo && D.geo[key], cur0), og = usdSeg(D.ord && D.ord[key], cur0);
  if (gg) yield segChart(gg, f.cur || 'USD');
  const g2 = usdSeg(D.geo2 && D.geo2[key], cur0);   // 회사 IR 의 자세한 지역(휴젤 톡신·필러, 12/23)
  if (g2) yield segChart(g2, f.cur || 'USD');
  const gy = D.geoy && D.geoy[key];                 // 분기에 지역을 안 내는 회사 — 연간 막대(회원님 12/25). 늘 쌓은 막대로
  if (gy) { const g = usdYear(gy); yield segDraw(g, g.names, g.pts, g.usd ? 'USD' : gy.cur, ''); }
  if (og) yield segChart(og, f.cur || 'USD');
  // 운영 지표(매장 수·회원 수 — 회원님 12/15 핏이지) — 지표마다 그림 하나. 단위가 돈이 아니라 환산하지 않는다.
  // 값이 증가율인 지표(pctv — 메타 광고 Q·P, 12/23)는 매출용 규칙(4배 뛰면 기준 바뀜 등)을 안 거치고 바로 그린다
  for (const k of (D.kpi && D.kpi[key]) || []) { const g = Object.assign({ kpi: 1 }, k);
    yield k.pctv ? segDraw(g, k.names, onAxis(k.pts, k.names.length), '', '') : segChart(g, ''); }
  // 사업부·지역 그림 밑에도 같은 기간 막대 — 맨 위까지 올라가지 않고 고치게(회원님 12/10)
  // 사업부·지역 밑 기간 막대도 뺐다(12/12) — 각 차트의 분기 글씨 줄로 고른다
  yield rtSegBlock(key);
  if (m === 'jp' || m === 'us') { yield '<div class="ghslot" data-key="' + key + '"></div>'; setTimeout(ghFill, 0); }
  // 맨 아래 실적 브리핑 — 차트를 못 읽고 지나가도 요점은 남게.
  yield briefBlock(key, f0, D.seg[key]);   // 브리핑 글은 원래 통화 그대로
}

/* ── 실적 브리핑 ─────────────────────────────────────────────
   차트를 글로 읽어주는 칸. 캘린더이자 스크리닝 화면이라는 목적에서 왔다 —
   눌렀을 때 "얼마나, 어디가, 몇 분기째"가 한눈에 잡혀야 한다.

   **가진 수치에서만 만든다.** 매출·영업이익·부문(위 차트와 같은 자료)의 요약은
   기계가 만들고, 수치에 없는 것 — 왜 잘 됐는지, 회사가 뭐라고 했는지 — 은
   공시에서 수집·번역된 것이 있을 때만(D.briefs · D.fcst) 출처를 달아 낸다.
   없으면 그 줄이 안 나올 뿐, 지어내지 않는다.

   한국어 코멘트는 (종목, 분기) 열쇠다. 다음 분기가 나오면 자동으로 내려간다 —
   지난 분기 이야기가 새 분기 옆에 붙어 있는 것이 가장 나쁜 거짓말이라서다. */
function briefMoney(v, cur) {
  const U = curOf(cur);
  const a = Math.abs(v);
  const hit = U.steps.find(([n]) => a >= n) || (U.steps === STEP_SM && a >= 1e3 ? [1e6, 'M'] : null);
  const num = hit ? (a / hit[0] >= 100 ? Math.round(v / hit[0]).toLocaleString()
                                       : (v / hit[0]).toFixed(a / hit[0] >= 1 ? 1 : 2)) + hit[1]
                  : fmtN(v);
  return num + ' ' + U.ko;
}
const briefPct = r => (r >= 0 ? '+' : '') + Math.round(r * 100) + '%';
const briefCls = r => r >= 0 ? 'up' : 'dn';
function briefBlock(key, f, sg) {
  /* 숫자를 되읊지 않는다 — 매출·YoY·연속 증수 따위는 위 차트가 이미 말한다.
     회원님이 정확히 그렇게 짚었다: "이건 이미 차트로도 충분해. 이유를 알고
     싶은거야." 여기 서는 것은 차트에 없는 두 가지뿐이다.
       · 왜 잘/못 됐는지 — 공시(보도자료)가 설명한 이유를 옮긴 코멘트
       · 회사가 공시한 가이던스와 그 변화
     둘 다 없으면 칸 자체를 내지 않는다. */
  const lines = [];
  /* 회사 가이던스 — 일본 결산단신의 통기 예상. 회사가 공시한 수치다. */
  const fc = D.fcst && D.fcst[key];
  if (fc && (fc.rev || fc.opi)) {
    let s = '회사 통기 예상(공시): ';
    const parts = [];
    if (fc.rev) parts.push('매출 ' + briefMoney(fc.rev, (f && f.cur) || 'JPY'));
    if (fc.opi != null) parts.push('영업이익 ' + briefMoney(fc.opi, (f && f.cur) || 'JPY'));
    s += parts.join(' · ');
    if (fc.prevOpi && fc.opi != null) {
      const g = (fc.opi - fc.prevOpi) / Math.abs(fc.prevOpi);       // 옛 예상이 적자면 나눗셈만으로는 방향이 뒤집힌다(도쿄제철 -40억 → +10억이 '하향')
      if (Math.round(g * 100))
        s += ' — 직전 예상 대비 영업이익 <b class="' + briefCls(g) + '">' +
             briefPct(g) + ' ' + (g > 0 ? '상향' : '하향') + '</b>';
      else s += ' — 직전 예상 유지';
    } else if (fc.prevRev && fc.rev) {
      const g = fc.rev / fc.prevRev - 1;
      if (Math.round(g * 100))
        s += ' — 직전 예상 대비 매출 <b class="' + briefCls(g) + '">' +
             briefPct(g) + ' ' + (g > 0 ? '상향' : '하향') + '</b>';
    }
    lines.push(s);
  }
  /* (6) 공시 원문에서 옮긴 한국어 코멘트.
     **그 종목의 가장 최근 발표에 대한 것일 때만 낸다.** 분기 라벨로 대조하면
     회계연도가 어긋난 회사에서 깨진다(AMAT 의 '3분기'가 우리 라벨로는 2Q26).
     발표일로 가른다 — 캘린더가 그 종목의 더 새로운 발표(오늘 이하)를 알고
     있으면 이 코멘트는 지난 분기 이야기이므로 내리지 않는다. */
  const br = D.briefs && D.briefs[key];
  if (br && br.ko && br.date) {
    let newest = '';
    ROWS.forEach(r => {
      if (keyOf(r) === key && r[0] <= D.today && r[0] > newest) newest = r[0];
    });
    const gap = newest ? (new Date(newest) - new Date(br.date)) / 864e5 : 0;
    if (gap <= 3)
      lines.push('<span class="brko">' + esc(br.ko) + '</span> <i>(' +
                 esc(br.date.slice(5).replace('-', '/')) + ' 발표 · 출처 ' +
                 esc(br.src || '실적 공시 보도자료') + ')</i>');
  }
  if (!lines.length) return '';
  return '<div class="brief"><h4>왜 이랬나 — 실적 브리핑</h4><ul>' +
    lines.map(l => '<li>' + l + '</li>').join('') + '</ul></div>';
}

const SRC_KO = { sec: 'SEC 공식 재무제표', sa: 'stockanalysis.com', yahoo: 'Yahoo Finance',
                 tdnet: 'TDnet 결산단신 (공식 공시)', tdold: '결산단신 (TDnet·JPX 공시 보관소)',
                 mix: 'SEC 공식 재무제표 + stockanalysis.com' };

/* 부문 색. 여덟이면 웬만한 회사는 덮는다. 그 이상은 되풀이한다. */
// 매출 Breakdown 색(12/11 회원님): 엑셀 기본색은 어두운 바탕에서 탁하고 빨강·주황이 헷갈렸다 — 실적 비교 칸의 밝은 색(CMP_COLORS)과 같게.
const SEG_COLORS = ['#4DA6FF', '#FF8C42', '#FF5C7A', '#3FD9A0', '#B98CFF', '#FFD34D', '#5CE1E6', '#FF9ECF', '#A3E635', '#F5F5F5'];

/* 사업부별 매출 — 쌓은 막대.
   "매출이 늘었다"보다 "어디서 늘었다"가 중요할 때가 있다. 로켓랩은 발사 서비스와
   우주 시스템이 따로 움직이고, SEA 는 쇼피·가레나·머니가 따로 논다.
   조각마다 숫자를 적되, 조각이 얇으면 글자가 삐져나오므로 생략한다. */
/* 가이던스 변천 — 회사 연간 전망이 결산단신·보도자료마다 어떻게 바뀌었나. 텔레그램 그림(realtime/shot.py)도
   이 함수를 그대로 찍는다. 일본은 결산단신 예상, 미국은 실적 보도자료의 연간 전망(AI 판독). */
/* 연간 전망 없이 다음 분기(누계) 전망만 내는 회사(키옥시아·디스코) — 분기마다 「회사 전망 vs 실제」 막대.
   누계 전망 − 그 공시의 실적 누계 = 다음 분기 단독 전망. 실제는 사이트 분기 실적. 같은 class·색을 쓴다. */
function tgGuideQ(q, title, f, key) {
  const pts = {}; ((f && f.points) || []).forEach(p => { pts[p[0]] = p; });
  // 아래 줄에 회사 회계연도 표기(FY3Q27) — 연간 가이던스 그림과 같은 규칙
  const row = (typeof ROWS !== 'undefined' && key) ? ROWS.find(x => keyOf(x) === key) : null;
  const fmm = row && /(\d+)월/.exec(row[3] || ''), fm = fmm ? +fmm[1] : 0;
  const fyq = end => { if (!fm) return ''; const y = +end.slice(0, 4), m = +end.slice(5, 7);
    return 'FY' + ((((m - fm - 1) % 12) + 12) % 12 / 3 + 1 | 0) + 'Q' + String((m <= fm ? y : y + 1) % 100).padStart(2, '0'); };
  const mo = s => (+s.slice(0, 4)) * 12 + (+s.slice(5, 7));
  const cols = [];
  Object.keys(q).sort().forEach(end => {
    const r = q[end];
    let v = null;
    if (r.src === 'ir' || (!r.base_end && r.months === 3)) v = r.fc;
    else if (r.base && r.base_end && r.months - (mo(r.base_end) - mo(r.start.slice(0, 7)) + 1) === 3)
      v = r.fc.map((a, i) => a == null || r.base[i] == null ? null : a - r.base[i]);
    if (!v) return;
    const lab = Math.ceil((+end.slice(5, 7)) / 3) + 'Q' + end.slice(2, 4);
    cols.push({ end, lab, fc: v, act: pts[lab] ? [pts[lab][1], pts[lab][2]] : null, pub: r.pub });
  });
  if (cols.length < 1) return '';
  const last = cols[cols.length - 1].end;
  // 연간 가이던스와 같은 모양 — 분기마다 「전망」(직전 실적 발표 때 낸 이 분기 예상)과 「실제」 두 막대를 붙여 세운다
  const one = (k, name) => {
    const cs = cols.filter(c => c.fc[k] != null);                 // 회사가 전망을 낸 분기만(실제만 있는 칸은 비교가 안 된다)
    if (cs.length < 2) return '';
    const raw = cs.flatMap(c => [c.fc[k], c.act ? c.act[k] : null]).filter(v => v != null);
    const U = unitFor(Math.max(...raw.map(Math.abs)), 'JPY');
    const n = cs.length * 2;
    const mx = niceMax(Math.max(...raw.map(v => v / U.div), 1));
    const W = Math.max(820, n * 28), L = axL(58, [mx / 2, mx].map(fmtN)), R = 20, B = 40, T = 40, H = 360, BASE = H - B;
    const step = (W - L - R) / n, cx = i => L + step * i + step / 2;
    const y = v => BASE - (BASE - T) * Math.max(v, 0) / mx;
    const wide = t => String(t).length * 13 * 0.6 > step * 0.96;
    let s = [0, mx / 2, mx].map(v => '<line class="fz" x1="' + L + '" y1="' + y(v).toFixed(1) + '" x2="' + (W - R) +
      '" y2="' + y(v).toFixed(1) + '"/><text class="fx" x="' + (L - 8) + '" y="' + (y(v) + 5).toFixed(1) +
      '" text-anchor="end" style="font-size:15px">' + fmtN(v) + '</text>').join('');
    cs.forEach((c, ci) => {
      const now = c.end === last;
      [[c.fc[k], now && !c.act ? '#FFCB05' : '#5B9BD5', '전망'], [c.act ? c.act[k] : null, '#d7dde3', '실제']].forEach(([raw1, fill, tag], j) => {
        const i = ci * 2 + j;
        if (raw1 == null) return;
        const v = raw1 / U.div, hot = fill === '#FFCB05';
        let ty = y(v) - 6;
        if (wide(fmtN(v)) && j) ty -= 15;
        s += '<rect x="' + (cx(i) - step * 0.36).toFixed(1) + '" y="' + y(v).toFixed(1) + '" width="' + (step * 0.72).toFixed(1) +
          '" height="' + Math.max(BASE - y(v), 1).toFixed(1) + '" style="fill:' + fill + '"/>' +
          '<text class="vn rev" x="' + cx(i).toFixed(1) + '" y="' + ty.toFixed(1) + '" text-anchor="middle" style="font-size:16px;font-weight:800' +
          (hot ? ';fill:#FFCB05' : '') + '">' + fmtN(v) + '</text>';
      });
      const x0 = cx(ci * 2) - step / 2;
      if (ci > 0) s += '<line x1="' + x0.toFixed(1) + '" y1="' + (BASE + 3) + '" x2="' + x0.toFixed(1) + '" y2="' + (H - 2) +
        '" style="stroke:rgba(255,255,255,.22);stroke-width:1"/>';
      s += '<text class="fx" x="' + (x0 + step).toFixed(1) + '" y="' + (BASE + 24) + '" text-anchor="middle" style="font-size:15px;font-weight:800;fill:' +
        (now ? '#FFCB05' : '#e6edf3') + '">' + c.lab + '</text>';
    });
    return '<div class="finhead sub">' + name + ' <span class="dim">(단위: ' + U.ko + ')</span></div>' +
      '<div class="finbox"><svg viewBox="0 0 ' + W + ' ' + H + '" class="finsvg">' + s + '</svg></div>';
  };
  const a = one(0, '다음 분기 매출 가이던스'), b = one(1, '다음 분기 영업이익 가이던스');
  if (!a && !b) return '';
  return '<div class="finwrap"><div class="finhead">' + title + ' 다음 분기 가이던스 vs 실제' +
    '<span class="dim"><b style="color:#5B9BD5">■</b> 회사 전망 <b style="color:#d7dde3">■</b> 실제 <b style="color:#FFCB05">■</b> 최신 전망</span></div>' +
    '<p class="finnote" style="margin:0 0 6px">이 회사는 연간 전망을 안 내고 <b>다음 한 분기(3개월)</b> 전망만 냅니다 · ' +
    '「4Q26」 묶음 = 직전 실적 발표 때 낸 4Q26 매출 전망(파랑)과 4Q26 실제(회색)</p>' +
    a + b + '<p class="finnote" style="text-align:right">자료: 회사 결산단신·설명자료</p></div>';
}
function tgGuide(gh, title, mkt, key) {
  const q = gh && gh._q, rv = (gh && gh._r) || {};
  if (q || (gh && gh._r)) { gh = Object.assign({}, gh); delete gh._q; delete gh._r; }
  const fyN = Object.values(gh || {}).reduce((n, v) => n + Object.keys(v).filter(s => s !== '실제').length, 0);
  if (q && fyN < 3) return tgGuideQ(q, title, key ? D.fin[key] : null, key);
  const ST = ['최초', '1Q', '2Q', '3Q'];
  // 결산월이 아닌 칸(반기 예상이 연간인 척 들어온 것 — 무라타 2025-09 의 8,300)은 뺀다. 가장 흔한 결산월만.
  const cnt = {};
  Object.keys(gh).forEach(f => { cnt[f.slice(5, 7)] = (cnt[f.slice(5, 7)] || 0) + Object.keys(gh[f]).length; });
  const fmo = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a])[0];
  let fys = Object.keys(gh).filter(f => f.slice(5, 7) === fmo).sort();
  // 결산월을 바꾼 회사(니토리·다이후쿠·스미토모중기계…)는 **지금 결산월**의 해도 넣는다 — 바꾸기 전 해에서 그림이 멈춰 있었다(12/24).
  // 그런 회사에서만 반기 예상(여섯 달 뒤 끝나는 해가 따로 있고 매출이 그 4분의 3도 안 되는 칸)과 옛 결산월로 남은 앞날 칸을 뺀다.
  const end = ((key && D.fcst && D.fcst[key] || {}).end || '').slice(0, 7), cur = end.slice(5);
  if (cur && cur !== fmo) {
    const rv = f => ['실제', '3Q', '2Q', '1Q', '최초'].reduce((v, s) => v || ((gh[f] || {})[s] || [])[0], 0) || 0;
    const half = f => { const m = +f.slice(0, 4) * 12 + +f.slice(5, 7) + 5; return rv(f) > 0 && rv(f) < 0.75 * rv((m - m % 12) / 12 + '-' + String(m % 12 + 1).padStart(2, '0')); };
    const both = Object.keys(gh).filter(f => (f.slice(5, 7) === fmo || f.slice(5, 7) === cur) && f <= end && !half(f)).sort();
    if (both.length) fys = both;
  }
  fys = fys.slice(-8);                                                       // 가급적 오래전부터(회원님 10/30)
  // 업적예상 수정(결산단신 사이에 낸 것)은 낸 날짜 차례대로 단계 사이에 끼운다. 결산단신은 결산기 끝 10·7·4·1달 전에 나온다.
  const PUB = { '최초': 10, '1Q': 7, '2Q': 4, '3Q': 1 };
  const seqOf = (f, gi) => {
    let st = ST;
    const rs = (rv[f] || []).filter(r => r && r[0] && r[1]);
    if (gi === fys.length - 1 && !gh[f]['실제']) {
      const got = ST.filter(s => gh[f][s]);
      if (got.length) st = ST.slice(0, ST.indexOf(got[got.length - 1]) + 1);
      else if (rs.length) st = [];
    }
    const fy = +f.slice(0, 4), fm = +f.slice(5, 7);
    const it = st.map((s, i) => ({ f, s, o: i * 2, vals: gh[f][s] }));
    rs.forEach(r => {
      const m = fy * 12 + fm - (+r[0].slice(0, 4) * 12 + +r[0].slice(5, 7));
      let after = -1;
      ST.forEach((s, i) => { if (PUB[s] >= m) after = i; });
      it.push({ f, s: '수정', d: r[0], o: after * 2 + 1, vals: r[1] });
    });
    it.sort((a, b) => a.o - b.o || (a.d || '').localeCompare(b.d || ''));
    if (gh[f]['실제']) it.push({ f, s: '실제', o: 99, vals: gh[f]['실제'] });
    it.forEach((c, i) => { c.id = f + ':' + i; });
    return it;
  };
  let last = null;
  fys.forEach((f, gi) => seqOf(f, gi).forEach(c => { if (c.s !== '실제' && c.vals) last = c.id; }));
  const cols = [];
  fys.forEach((f, gi) => seqOf(f, gi).forEach((c, j) => cols.push(Object.assign({}, c, { first: j === 0 }))));
  const n = cols.length;
  // 실적 차트(finChart)와 같은 모양 — 막대를 붙이고, 분기 이름은 세워 쓰고, 회계연도 칸막이는 이름 줄에만(회원님 11/01 시안 C')
  const one = (k, name) => {
    const raw = cols.map(c => c.vals ? c.vals[k] : null);
    if (raw.filter((v, i) => v != null && cols[i].s !== '실제').length < 2) return '';   // 실제만 있는 칸은 안 그린다
    const U = k === 2 && mkt === 'us' ? { div: 1, ko: 'USD/주' }
            : unitFor(Math.max(...raw.filter(v => v != null).map(Math.abs)), mkt === 'jp' ? 'JPY' : 'USD');
    const vals = raw.map(v => v == null ? null : v / U.div);
    const mx = niceMax(Math.max(...vals.filter(v => v != null), 1));
    const W = Math.max(820, n * 28), L = axL(58, [mx / 2, mx].map(fmtN)), R = 20, B = 80, T = 40, H = 400, BASE = H - B;
    const step = (W - L - R) / n, cx = i => L + step * i + step / 2;
    const y = v => BASE - (BASE - T) * Math.max(v, 0) / mx;
    const wide = t => String(t).length * 13 * 0.6 > step * 0.96;
    let s = [0, mx / 2, mx].map(v => '<line class="fz" x1="' + L + '" y1="' + y(v).toFixed(1) + '" x2="' + (W - R) +
      '" y2="' + y(v).toFixed(1) + '"/><text class="fx" x="' + (L - 8) + '" y="' + (y(v) + 5).toFixed(1) +
      '" text-anchor="end" style="font-size:15px">' + fmtN(v) + '</text>').join('');
    const grp = {};
    cols.forEach((c, i) => {
      (grp[c.f] = grp[c.f] || []).push(i);
      const fy = +c.f.slice(0, 4), fm = +c.f.slice(5, 7);
      const back = { '최초': 12, '1Q': 9, '2Q': 6, '3Q': 3, '실제': 0, '수정': 0 }[c.s];
      let em = fm - back, ey = fy;
      while (em <= 0) { em += 12; ey -= 1; }
      // 아래 이름: 그 전망을 낸 실적 발표의 분기(1Q24 = 1Q24 실적 발표 때). 실제 결과 막대는 「실제」(회원님 11/01: 1Q23 이라 헷갈렸다)
      const lab = c.s === '수정' ? '수정 ' + c.d.slice(5, 7) + '/' + c.d.slice(8, 10) : c.s === '실제' ? '실제'
                : Math.ceil(em / 3) + 'Q' + String(ey % 100).padStart(2, '0');
      if (c.first && i > 0) s += '<line x1="' + (cx(i) - step / 2).toFixed(1) + '" y1="' + (BASE + 3) + '" x2="' + (cx(i) - step / 2).toFixed(1) +
        '" y2="' + (H - 2) + '" style="stroke:rgba(255,255,255,.22);stroke-width:1"/>';
      s += '<text class="fx' + (c.id === last ? ' now' : '') + '" transform="translate(' + (cx(i) + 4).toFixed(1) + ',' + (BASE + 8) +
        ') rotate(-90)" text-anchor="end" style="font-size:15px' + (c.s === '수정' ? ';fill:#F28C28' : c.s === '실제' ? ';fill:#e6edf3' : '') + '">' + lab + '</text>';
      const v = vals[i];
      if (v == null) return;
      const now = c.id === last;
      const fill = c.s === '실제' ? '#d7dde3' : now ? '#FFCB05' : c.s === '수정' ? '#F28C28' : '#5B9BD5';
      let ty = y(v) - 6;
      if (wide(fmtN(v)) && i % 2) ty -= 15;
      s += '<rect x="' + (cx(i) - step * 0.34).toFixed(1) + '" y="' + y(v).toFixed(1) + '" width="' + (step * 0.68).toFixed(1) +
        '" height="' + Math.max(BASE - y(v), 1).toFixed(1) + '" style="fill:' + fill + '"/>' +
        '<text class="vn rev" x="' + cx(i).toFixed(1) + '" y="' + ty.toFixed(1) + '" text-anchor="middle" style="font-size:16px;font-weight:800' +
        (now ? ';fill:#FFCB05' : '') + '">' + fmtN(v) + '</text>';
    });
    Object.keys(grp).forEach(f => {
      const ix = grp[f], xm = (cx(ix[0]) + cx(ix[ix.length - 1])) / 2;
      s += '<text class="fx" x="' + xm.toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" style="font-size:16px;font-weight:800;fill:#e6edf3">FY' +
        f.slice(2, 4) + ' 연간</text>';
    });
    return '<div class="finhead sub">' + name + ' <span class="dim">(단위: ' + U.ko + ')</span></div>' +
      '<div class="finbox"><svg viewBox="0 0 ' + W + ' ' + H + '" class="finsvg">' + s + '</svg></div>';
  };
  const a = one(0, '연간 매출 가이던스'), b = one(1, '연간 영업이익 가이던스');
  const c = mkt === 'us' ? one(2, '연간 EPS 가이던스') : b ? '' : one(2, '연간 순이익 가이던스');
  if (!a && !b && !c) return '';
  return '<div class="finwrap"><div class="finhead">' + title + ' 가이던스 변천' +
    '<span class="dim"><b style="color:#5B9BD5">■</b> 가이던스 <b style="color:#F28C28">■</b> 수정 공시 <b style="color:#d7dde3">■</b> 실제 <b style="color:#FFCB05">■</b> 최신</span></div>' +
    a + b + c + '<p class="finnote" style="text-align:right">자료: ' + (mkt === 'us' ? '회사 실적 보도자료(SEC 8-K, AI 판독)' : '회사 결산단신(TDnet·JPX)') + '</p></div>';
}
let GH = null;
function ghFill() {
  const slots = document.querySelectorAll('.ghslot:not([data-done])');
  if (!slots.length) return;
  const go = () => slots.forEach(el => {
    el.dataset.done = 1;
    const key = el.dataset.key, m = key.split(':')[0], put = h => { if (el.ghWas !== h) el.innerHTML = el.ghWas = h; };
    const g = JSON.parse(JSON.stringify(Object.assign({}, (GH || {})[key] || {}, GHS[key] || {})));   // 서버에서 방금 받은 것이 이긴다
    if (GQS[key]) g._q = GQS[key];
    if (GRS[key]) g._r = GRS[key];
    const F = D.ann && D.ann[key];
    ((F && F.y) || []).forEach(y => { if (!y[5] && y[1] && g[y[0].slice(0, 7)]) g[y[0].slice(0, 7)]['실제'] = g[y[0].slice(0, 7)]['실제'] || [y[1], y[2]]; });
    if (!g._q && Object.entries(g).filter(([k]) => k !== '_q' && k !== '_r').reduce((n, [, v]) => n + Object.keys(v).filter(s => s !== '실제').length, 0) < 3) {
      // 원문을 다 찾아봐도 연간 전망이 없는 회사(키엔스·디스코…) — 비어 보이면 수집 실패로 읽히니 그렇다고 적는다
      if (NOG[key]) put('<div class="finwrap"><div class="finhead">가이던스 변천</div><p class="finnote">' +
        esc(NOG[key]) + '입니다. 결산단신 원문에 연간 실적 전망이 없습니다.</p></div>');
      return;
    }
    try { put(tgGuide(g, '', m, key)); } catch (e) {}
  });
  if (GH) return go();
  fetch('./data/guide_site.json?t=' + Math.floor(Date.now() / 6e5)).then(r => r.json())
    .then(j => { GH = j; go(); }).catch(() => {});
}
// 분기 이름(3Q26 · 1H25 · 2026-03-31)이 2018년 이후인가 — 차트는 1Q18 부터 그린다.
function labFrom18(l) {
  const m = /^\d[QH](\d\d)$/.exec(l || '');
  if (m) return +m[1] >= 18;
  const d = /^(\d{4})-/.exec(l || '');
  return d ? +d[1] >= 2018 : true;
}
// 빈 분기가 있으면 **마지막 빈칸 뒤부터** 그린다(회원님 11/01 (가): 원본이 끝내 없는 기간은 앞을 잘라 빈칸 없이).
// 빈칸 뒤가 한 칸뿐이면 자르지 않는다(그림이 안 된다) — 그건 자료를 메워야 할 자리다.
function noGapFrom(labs) {
  const ix = l => { const m = /^(\d)([QH])(\d\d)$/.exec(l || ''); return m ? (+m[3]) * (m[2] === 'Q' ? 4 : 2) + (+m[1]) - 1 : null; };
  let start = 0;
  for (let a = 1; a < labs.length; a++) {
    const x = ix(labs[a - 1]), y = ix(labs[a]);
    if (x != null && y != null && y - x > 1) start = a;
  }
  return labs.length - start >= 2 ? start : 0;
}
function segChart(sg, cur) {
  /* 사업부별 매출 — **선 그래프**(회원님 10/30: 누적 막대 말고 부문마다 선으로, 시계열이 보이게).
     축은 부문 하나의 최댓값으로 잡는다(합계가 아니라). 점마다 값을 적되, 같은 칸에서 글자끼리
     부딪히면 아래로 내려 적는다. 색·글꼴·축·범례는 사이트의 다른 차트와 같은 것을 쓴다. */
  let pts = (sg.pts || []).filter(p => labFrom18(p[0])).slice(-40);   // 1Q18 부터(회원님 10/30·11/02)
  if (pts.length < 2) return '';
  const names = sg.names || [];
  // 공시 기준이 바뀐 자리를 손으로 적어 둔 회사(sg.marks — 실리콘투 지역 3Q24 나라 목록 바뀜, 회원님 12/14 "그외 해외로 뭉뚱그리지 말구")는
  // 둘로 나누지 않고 한 그림에 옛·새 이름을 다 그린 뒤 그 자리에 점선을 긋는다(segLines 의 marks).
  if (sg.marks) return segDraw(sg, names, onAxis(pts, names.length), cur, '');
  // **사업부 기준이 바뀌면 차트를 둘로 — 지금 기준과 옛 기준**(회원님 10/30: "둘 다 보여줘, 옛 기준은 최대한").
  // 바뀐 자리 ① 지금 매출의 10% 넘는 큰 부문이 한 분기 만에 4배 넘게 뛰거나 1/4 밑으로(인텔 Foundry 2024 개편)
  //          ② 최근 두 분기에 값이 없는 부문(옛 이름)이 마지막으로 값을 가진 다음 분기.
  // 빈 칸은 근거로 안 쓴다(수집 구멍일 수 있다).
  // 손으로 깐 값이 '전 분기 한 표·한 기준'이면(sg.one) ① 을 쓰지 않는다 — 애니컬러 이벤트처럼 분기마다 들쭉날쭉한
  // 부문(1 → 741, 69 → 1,707)을 기준 바뀜으로 잘못 읽어 옛 분기를 지우던 것(회원님 12/14 "이벤트 매출은 왜 2개밖에?").
  let cut = 0;
  if (!sg.one) {
    const lastRow = pts[pts.length - 1];
    const tot = lastRow.slice(1).reduce((a, v) => a + (v > 0 ? v : 0), 0);
    const big = names.map((_, j) => j).filter(j => lastRow[j + 1] != null && lastRow[j + 1] >= tot * 0.1);
    // 다만 **부문 이름이 앞뒤로 똑같고 모두 한 방향으로 움직였으면**(다 늘거나 다 줄면) 기준 바뀜이 아니라 인수·회복·급성장이다 —
    // 그 자리에서 자르지 않는다(회원님 12/15 이글루: 파이오링크 편입으로 솔루션이 15배 → 옛 기준으로 갈려 1Q18~3Q25 가 따로 놀았다.
    // 전수 381종목 — 로열캐리비안 3Q21 회복 · 부킹 3Q20 등). 기준 바뀜은 한쪽이 늘고 다른 쪽이 줄거나(옮겨 감) 이름이 바뀐다.
    for (let i = pts.length - 1; i > 0; i--) {
      // 계절 타는 부문(이글루 솔루션: 4분기에 몰려 1Q 가 4Q 의 1/17)은 전년 같은 분기와도 4배 넘게 달라야 바뀐 자리로 본다(12/15).
      const jump = (a, b) => a != null && b != null && a > 0 && (b / a > 4 || b / a < 0.25);
      if (big.some(j => jump(pts[i - 1][j + 1], pts[i][j + 1]))) {
        const has = r => names.map((_, j) => j).filter(j => r[j + 1] != null && r[j + 1] > 0 && pts.slice(-2).some(q => q[j + 1] != null));
        const A = has(pts[i - 1]), B = has(pts[i]);
        const rs = A.map(j => pts[i][j + 1] / pts[i - 1][j + 1]);
        const oneWay = A.length && A.join() === B.join() && (rs.every(x => x >= 0.7) || rs.every(x => x <= 1.43));
        const season = !big.some(j => { const b = pts[i][j + 1], y = i >= 4 ? pts[i - 4][j + 1] : null;
                                       return jump(pts[i - 1][j + 1], b) && (y == null || !(y > 0) || jump(y, b)); });
        // 한 기간만 튄 것(일회성 계약금 — 엑스탈파이 1H25 신약 발굴 435, 앞뒤 43·103, 회원님 12/21 "같은 매출인데 왜 구분")은
        // 기준 바뀜이 아니다: 부문 이름이 앞뒤로 같고, 튄 부문마다 두 기간 전과 견주면 4배 안쪽이면 자르지 않는다.
        const spike = i >= 2 && A.length && A.join() === B.join() &&
          big.every(j => !jump(pts[i - 1][j + 1], pts[i][j + 1]) || (pts[i - 2][j + 1] > 0 && !jump(pts[i - 2][j + 1], pts[i][j + 1])));
        if (!oneWay && !season && !spike && pts.length - i >= 2) cut = i;
        break;                                        // 가장 최근 자리만 본다 — 가짜면 안 자를 뿐 더 앞을 찾지 않는다(찾으면 옛 분기를 더 잃었다, 시험 116종목)
      }
    }
  }
  const live = new Set(names.map((_, j) => j).filter(j => pts.slice(-2).some(r => r[j + 1] != null)));
  if (live.size >= 2 && live.size < names.length) {
    let lastDead = -1;
    pts.forEach((r, i) => { if (r.slice(1).some((v, j) => v != null && !live.has(j))) lastDead = i; });
    // 끝난 줄이 **늘 매출의 5% 미만**이고 남은 부문이 그 자리 앞뒤로 다 있으면 기준 바뀜이 아니다 — 자잘한 '기타'·조정 줄이 끊긴 것뿐
    // (이글루 3Q24 '기타' 6억 하나가 4Q24 를 기준 바뀐 자리로 만들었다). 그 줄은 아래 onlyLive 가 지운다. 전수 157종목.
    const tot = r => r.slice(1).reduce((a, v) => a + (v > 0 ? v : 0), 0);
    const tiny = names.map((_, j) => j).filter(j => !live.has(j)).every(j => pts.every(r => !(r[j + 1] > 0) || r[j + 1] < tot(r) * 0.05));
    const keep = lastDead >= 0 && [...live].every(j => pts[lastDead][j + 1] != null);
    if (!cut && lastDead >= 0 && pts.length - (lastDead + 1) >= 2 && !(tiny && keep)) cut = lastDead + 1;
  }
  const onlyLive = r => [r[0]].concat(r.slice(1).map((v, j) => live.size >= 2 && !live.has(j) ? null : v));
  let nowPts = pts.slice(cut).map(onlyLive);
  const oldPts = pts.slice(0, cut);
  const span = ps => { const r = ps.filter(q => q.slice(1).some(v => v != null)); return r[0][0] + '~' + r[r.length - 1][0]; };
  const nowSpan = cut ? span(nowPts) : '';
  // **기준이 바뀌어도 그대로 이어지는 사업부는 옛 분기까지 잇는다**(회원님 11/11: "핵심 둘은 그대로잖아 — 이어 줘").
  // 이름이 같고(같은 칸) **바뀌는 자리에서 값도 이어질 때만**(앞뒤 두 분기 안의 값이 0.7~1.43배). 이름만 같고 내용이 바뀐 부문은 안 잇는다
  // (젠쇼: 옛 '레스토랑' 1,820억 = 외식 전체, 새 '레스토랑' 360억 — 이으면 매출이 1/5 로 꺼진 것처럼 보인다. '소매' 190억은 그대로라 잇는다).
  // 잇는 길 넷(바뀌는 자리의 마지막 옛 줄과 첫 새 줄을 견준다 — 회원님 11/11: "나머지도 다 이어줘"):
  //  ① 같은 이름·값이 이어짐 → 그대로 잇는다(위)   ② 남은 옛 부문 하나 ↔ 남은 새 부문 하나 → 이름만 바뀐 것, 잇는다
  //  ③ 남은 옛 부문 여럿 → 새 부문 하나(합쳐짐) → 새 부문 선을 옛 부문들의 합으로 앞까지 잇는다
  //  ④ 남은 옛 부문 하나 → 새 부문 여럿(쪼개짐) → **옛 기준 그림**의 그 선을 새 부문들의 합으로 지금까지 잇는다(젠쇼: 외식 = 스키야+하마스시+…)
  // ②~④는 '남은 것끼리의 매출 비중'이 앞뒤로 같을 때만(0.88~1.14배) — 비중이 다르면 다른 사업이 섞인 것이라 안 잇는다. 여럿↔여럿은 짝을 알 수 없어 안 잇는다.
  let carried = 0, joinTag = '', fwd = null;
  const carry = new Set();
  if (cut) {
    names.forEach((_, j) => {
      if (live.size >= 2 && !live.has(j)) return;
      const a = pts.slice(Math.max(0, cut - 2), cut).map(r => r[j + 1]).reverse().find(v => v != null && v > 0);
      const b = pts.slice(cut, cut + 2).map(r => r[j + 1]).find(v => v != null && v > 0);
      if (a && b && b / a >= 0.7 && b / a <= 1.43) carry.add(j);
    });
    const lastOld = pts[cut - 1], firstNew = pts[cut];
    const allJ = names.map((_, j) => j);
    const sumRow = (r, js) => js.reduce((a, j) => a + (r[j + 1] > 0 ? r[j + 1] : 0), 0);
    const oJ = allJ.filter(j => lastOld[j + 1] > 0), nJ = allJ.filter(j => firstNew[j + 1] > 0 && (live.size < 2 || live.has(j)));
    const Ro = oJ.filter(j => !carry.has(j)), Rn = nJ.filter(j => !carry.has(j));
    const tO = sumRow(lastOld, oJ), tN = sumRow(firstNew, nJ);
    const near = (x, y) => x > 0 && y > 0 && x / y >= 0.88 && x / y <= 1.14;
    let map = null;                                   // 옛 줄 -> 지금 기준 그림의 값(새 칸 n 에 넣을 값)
    if (Ro.length && Rn.length && tO > 0 && tN > 0 && tN / tO >= 0.7 && tN / tO <= 1.43 &&
        near(sumRow(lastOld, Ro) / tO, sumRow(firstNew, Rn) / tN)) {
      if (Rn.length === 1) {                          // ② 이름만 바뀜 · ③ 합쳐짐
        map = { n: Rn[0], from: Ro };
        joinTag = Ro.length === 1 ? ' · ' + names[Rn[0]] + ' ← ' + names[Ro[0]] : ' · ' + names[Rn[0]] + ' = 옛 ' + Ro.length + '개 합';
      } else if (Ro.length === 1)                     // ④ 쪼개짐 — 합에는 **나중에 생긴 새 부문도** 넣는다(젠쇼 즉석식품은 한 해 뒤 패스트푸드에서 갈라졌다 — 빼면 합이 꺼진다)
        fwd = { o: Ro[0], ns: allJ.filter(j => !carry.has(j) && (live.size < 2 || live.has(j)) && pts.slice(cut).some(r => r[j + 1] != null)) };
    }
    if (carry.size || map) {
      const head = pts.slice(0, cut).map(r => {
        const row = [r[0]].concat(r.slice(1).map((v, j) => carry.has(j) ? v : null));
        if (map) { const got = map.from.filter(j => r[j + 1] != null); if (got.length === map.from.length) row[map.n + 1] = sumRow(r, map.from); }
        return row;
      }).filter(r => r.slice(1).some(v => v != null));
      nowPts = head.concat(nowPts);
      carried = carry.size;
    }
  }
  // 합쳐 이은 줄이 있으면 YoY 는 그린 값끼리만 견준다(names 를 복사해 넘기면 segRender 가 원자료를 안 섞는다 — 섞으면 합친 첫 해 YoY 가 +96% 로 튄다)
  let html = segDraw(sg, joinTag ? names.slice() : names, onAxis(nowPts, names.length), cur,
    '');   // 회원님 12/9: '지금 기준 · … 앞 분기부터' 같은 안내 배지는 안 단다
  // 옛 기준 그림은 지금 기준이 짧을 때(8분기 미만)만 그린다 — 회원님 12/12: "새 브렉다운이 이미 잘 나오고 있다면 옛 기준은 거추장스럽다,
  // 옛 것이 지대한 영향을 미칠 때만 두자". 전수조사(12/12): 옛 그림 2,759개 중 2,253개는 지금 기준만 12분기 넘게 나왔다.
  const nowN = nowPts.filter(r => r.slice(1).some(v => v != null)).length;
  if (cut && oldPts.length >= 2 && nowN < 8) {
    // 옛 기준 그림: 안에서 이름만 바뀐 줄(끝난 다음 분기에 다른 이름이 같은 크기로 시작)은 한 줄로, 쪼개진 부문(④)은 새 부문들의 합으로 지금까지 잇는다.
    let op = oldPts.map(r => r.slice());
    const first = j => op.findIndex(r => r[j + 1] != null), last = j => { let k = -1; op.forEach((r, i) => { if (r[j + 1] != null) k = i; }); return k; };
    names.forEach((_, q) => {
      const fq = first(q);
      if (fq <= 0) return;
      const ps = names.map((_, p) => p).filter(p => p !== q && last(p) === fq - 1 && op[fq - 1][p + 1] > 0 && op[fq][q + 1] > 0 &&
        op[fq][q + 1] / op[fq - 1][p + 1] >= 0.7 && op[fq][q + 1] / op[fq - 1][p + 1] <= 1.43);
      if (ps.length === 1) op.forEach(r => { if (r[ps[0] + 1] != null) { r[q + 1] = r[ps[0] + 1]; r[ps[0] + 1] = null; } });
    });
    let tagO = '옛 기준 · ' + span(oldPts);
    if (fwd) {
      const tail = pts.slice(cut).map(r => {
        const row = [r[0]].concat(r.slice(1).map((v, j) => carry.has(j) ? v : null));
        const got = fwd.ns.filter(j => r[j + 1] != null);
        if (got.length * 2 >= fwd.ns.length) row[fwd.o + 1] = got.reduce((a, j) => a + r[j + 1], 0);
        return row;
      }).filter(r => r[fwd.o + 1] != null);
      if (tail.length) { op = op.concat(tail); tagO += ' · 그 뒤 ' + names[fwd.o] + ' = 지금 기준 ' + fwd.ns.length + '개 합'; }
    }
    html += segDraw(sg, names.slice(), onAxis(op, names.length), cur, tagO);
  }
  return html;
}

// 분기 칸을 실적 차트와 맞춘다 — 실적 축(SEG_AXIS)과 이 그림의 분기를 합쳐 빠진 분기 없이 잇는다.
// 값이 없는 분기는 빈칸으로 둔다(지어 넣지 않는다). 그래서 두 그림의 같은 분기가 위아래로 같은 자리에 선다.
let SEG_AXIS = null;
const qIx = l => { const m = /^(\d)([QH])(\d\d)$/.exec(l || ''); return m ? { k: m[2], i: (+m[3]) * (m[2] === 'Q' ? 4 : 2) + (+m[1]) - 1 } : null; };
const qLab = (k, i) => k === 'Q' ? (i % 4 + 1) + 'Q' + String(Math.floor(i / 4)).padStart(2, '0')
                                 : (i % 2 + 1) + 'H' + String(Math.floor(i / 2)).padStart(2, '0');
let SEG_RG = null;   // 상세창 기간 막대가 고른 칸(분기 번호) — 사업부·지역 그림도 그 기간만(12/10)
function onAxis(rows, nn) {
  const r0 = onAxis0(rows, nn);
  if (!SEG_RG) return r0;
  const r1 = r0.filter(r => { const q = cmpQi(r[0]); return q == null || (q >= SEG_RG[0] && q <= SEG_RG[1]); });
  return r1.length ? r1 : r0;                            // 고른 기간(1Q16~4Q17)에 이 그림 분기가 하나도 없으면 그대로 다 보인다
}
function onAxis0(rows, nn) {
  if (!rows.length) return rows;
  const k0 = (qIx(rows[0][0]) || {}).k;
  if (!k0 || rows.some(r => (qIx(r[0]) || {}).k !== k0)) return rows;
  const by = {}; rows.forEach(r => { by[r[0]] = r; });
  let ix = rows.map(r => qIx(r[0]).i);
  (SEG_AXIS || []).forEach(l => { const q = qIx(l); if (q && q.k === k0) ix.push(q.i); });
  const lo = Math.min(...ix), hi = Math.max(...ix);
  if (hi - lo > 60) return rows;
  const out = [];
  for (let i = lo; i <= hi; i++) { const l = qLab(k0, i); out.push(by[l] || [l].concat(Array(nn).fill(null))); }
  return out;
}

// 사업부별 매출 + 사업부별 YoY — 범례를 누르면 그 선을 끄고 켠다(회원님 11/01: "보기 싫은 건 지우고 보고 싶은 것만").
// 두 그림이 같은 범례를 쓴다. 끈 선은 축 계산에서도 빠져 남은 것들이 크게 보인다.
const SEGR = {};
let SEGN = 0;
// 조정 EBITDA · FCF · FCF−SBC 마진(회원님 12/17 로블록스) — 영업이익률 그림 바로 밑. 값은 build.py attach_mg(최근 4분기 합).
// 영업적자가 최근 4분기에 있거나 주식보상이 매출의 5% 이상인 미국 회사만 실린다. 위 실적 그림과 같은 분기 칸(SEG_AXIS)을 쓴다.
function mgChart(f) {
  const g = f && f.mg;
  if (!g || !g.p) return '';
  const rows = onAxis(g.p.filter(r => labFrom18(r[0]) && (!SEG_AXIS || SEG_AXIS.includes(r[0]))), 3);
  if (rows.filter(r => r.slice(1).some(v => v != null)).length < 2) return '';
  const sg = { kpi: 1, noYoY: 1, pctv: 1, unit: '%', ci: [0, 3, 1], ttl: '조정 EBITDA · FCF · FCF−SBC 마진',
    unitNote: '최근 4분기 합 ÷ ' + (g.b ? '부킹' : '매출') + ' · 자체 계산, 회사 공식 수치 아님' };
  return segDraw(sg, ['조정 EBITDA', 'FCF', 'FCF−SBC'], rows, 'USD', '');
}
function segDraw(sg, names, pts, cur, tag) {
  const id = 'sg' + (++SEGN);
  SEGR[id] = { sg, names, pts, cur, tag, off: new Set() };
  return '<div class="segwrap" data-sid="' + id + '">' + segRender(id) + '</div>';
}
// 검산을 못 통과한 채 실은 분기(회원님 11/11: "일단 실어봐") — 분기 이름을 주황으로 쓰고 '?' 를 붙인다. segRender 가 그 그림의 목록을 넣어 둔다.
let SEG_UVSET = null;
const uvS = l => SEG_UVSET && SEG_UVSET.has(l) ? ';fill:#f0a030' : '';
const uvQ = l => SEG_UVSET && SEG_UVSET.has(l) ? '?' : '';
/* 여러 선 그림의 점 숫자 자리(실적 비교, 12/22). 칸(분기)마다 숫자를 점과 같은 위아래 순서로 세우고, 그 안에서
   제 점에 가깝고 · 다른 숫자와 안 겹치고 · 선과 점을 덜 가리는 자리를 고른다. 옆 칸 숫자와도 안 겹치게 몇 번 되풀이한다.
   그래도 겹치면(칸이 아주 많을 때) 옛 분기 숫자부터 t = null — 숨겨 두고 마우스를 올리면 보인다. */
function fitLabs(its, o) {
  const FS = o.FS, UP = FS * 0.74, DN = FS * 0.04, GAP = FS * 0.96, ST = 2;
  const cw = ch => ch === '%' ? 0.9 : ch === ',' || ch === '.' ? 0.3 : ch === '-' ? 0.45 : 0.6;
  its.forEach(q => { q.w = [...o.fmt(q.v)].reduce((a, ch) => a + cw(ch), 0) * FS; q.lx = o.X ? o.X(q.x, q.w) : q.x; });   // lx: 숫자의 가운데(o.X 가 있으면 그림 안으로 당긴 자리)
  const T0 = Math.ceil(FS * 0.8), N = Math.max(1, Math.floor((o.BASE - 4 - T0) / ST) + 1);
  const cols = {}, by = {};
  its.forEach(q => { (cols[q.i] = cols[q.i] || []).push(q); (by[q.j] = by[q.j] || {})[q.i] = q; });
  const lineY = (j, x) => {                                  // 선 j 의 x 자리 높이(선이 없는 자리는 null)
    const L = lines[j];
    for (const [a, b] of L) if (x >= a.x && x <= b.x) return a.yy + (b.yy - a.yy) * (x - a.x) / (b.x - a.x || 1);
    return null;
  };
  const lines = {};
  Object.keys(by).forEach(j => { lines[j] = Object.keys(by[j]).filter(i => by[j][+i + 1]).map(i => [by[j][i], by[j][+i + 1]]); });
  its.forEach(q => {                                         // 자리마다의 값 — 숫자끼리의 겹침은 아래에서 더한다
    const xs = [-0.5, -0.33, -0.17, 0, 0.17, 0.33, 0.5].map(k => q.lx + k * q.w), hits = [];
    Object.keys(lines).forEach(j => xs.forEach(x => { const v = lineY(j, x); if (v != null) hits.push(v); }));
    const dots = its.filter(p => p !== q && Math.abs(p.x - q.lx) < q.w / 2 + 3);
    q.cost = [];
    for (let g = 0; g < N; g++) {
      const t = T0 + g * ST, top = t - UP, bot = t + DN, gap = bot < q.yy ? q.yy - bot : top > q.yy ? top - q.yy : -10;
      let c = gap < 8 ? (8 - gap) * 7 : Math.max(0, gap - 13) * 1.1;
      if ((top > q.yy) !== !!(o.pct && q.v < 0)) c += 3;      // 비기면 점 위(음수는 점 아래)
      hits.forEach(v => { if (v > top - 2 && v < bot + 2) c += 7; });
      dots.forEach(p => { if (p.yy > top - 5 && p.yy < bot + 5) c += 40; });
      q.cost.push(c);
    }
  });
  const ks = Object.keys(cols).map(Number).sort((a, b) => b - a), sp = Math.ceil(GAP / ST);
  ks.forEach(i => cols[i].sort((p, q) => p.yy - q.yy));
  for (let pass = 0; pass < 5; pass++) ks.forEach(i => {
    const C = cols[i], near = its.filter(p => p.i !== i && p.t != null), F = [];
    C.forEach((q, k) => {
      const nb = near.filter(p => Math.abs(p.lx - q.lx) < (p.w + q.w) / 2 + 1), row = [], from = [];
      let best = Infinity, bg = -1;
      for (let g = 0; g < N; g++) {
        const t = T0 + g * ST;
        let c = q.cost[g];
        nb.forEach(p => { const d = Math.abs(p.t - t); if (d < GAP) c += 150 + 300 * (1 - d / GAP); });
        if (k) { const h = g - sp; if (h >= 0 && F[k - 1].row[h] < best) { best = F[k - 1].row[h]; bg = h; } c += best; }
        row.push(c); from.push(bg);
      }
      F.push({ row, from });
    });
    let g = -1;
    for (let k = C.length - 1; k >= 0; k--) {
      const R = F[k].row, top = g < 0 ? N - 1 : g;
      if (g < 0) { g = 0; for (let x = 1; x <= top; x++) if (R[x] < R[g]) g = x; }
      C[k].t = isFinite(R[g]) ? T0 + g * ST : null;
      g = k ? F[k].from[g] : g;
      if (g < 0) { for (let m = k - 1; m >= 0; m--) C[m].t = null; break; }
    }
  });
  its.slice().sort((p, q) => q.i - p.i).forEach((q, n, A) => {
    if (q.t != null && A.slice(0, n).some(p => p.t != null && Math.abs(p.lx - q.lx) < (p.w + q.w) / 2 && Math.abs(p.t - q.t) < FS * 0.8)) q.t = null;
  });
  return its;
}
function segLines(names, pts, vis, opt) {
  // 선 그림 하나 — opt: { vals(i,j) -> 값|null, fmt, pct, H }
  // 생김새는 finChart 와 똑같이(회원님 11/02): 칸 30px · 좁으면 분기 이름을 세워 쓰고 · 글씨 13px 굵게 · 해마다 칸막이.
  const n = pts.length;
  const FS = opt.fs || 16, AX = opt.ax || 15;   // 실적 비교는 글씨를 키운다(회원님 12/9) — 다른 곳은 그대로 13px
  // 선 끝 이름표(회원님 12/11 가독성): 선 오른쪽 끝에 부문 **이름만**(값은 점 숫자 그대로) — 범례를 찾아 내려가지 않게.
  // '이름 + 값'으로 했더니 오른쪽이 길어져 캡처하기 나빠진다(회원님) — 이름만.
  // **분기 줄은 위 실적 그림과 딱 맞춘다**(회원님 12/11): 그림 칸을 좁혔더니 3Q26 이 위 그림과 어긋났다. 그래서 그림 칸(W·L·R)은
  // finChart 와 똑같이 두고, 이름표 자리(EX)만 오른쪽에 덧붙인다. SVG 를 그만큼 넓게 그려 배율을 위 그림과 같게(CSS --k).
  // 이름표가 그 자리를 넘으면 글씨를 조금 줄이고, 그래도 길면 두 줄로(아래 fit).
  const W = opt.W || Math.max(820, n * 28), L = opt.L || (opt.endLab ? 62 : 58), R = opt.endLab ? 56 : 52, MS = opt.net || opt.pct ? null : markSpots(opt.marks, pts, { L, R, W, AX }),
    MK = opt.net || (MS && MS.clash) ? netMarks(opt.marks, pts, { L, R, W, AX, K: opt.K || 1 }) : null, T = opt.pct ? 36 : MK ? MK.T : (opt.marks && opt.marks.length > 1 ? 64 : 46), H = (opt.H || 420) + (MK ? Math.max(0, MK.T - 64) : 0);   // 점선 이름이 둘 넘으면 두 줄 자리   // opt.W: 실적 비교의 작은 그림(폭 고정)
  // 이름표 자리 — 상세창 칸(950px)이 그림(900px)보다 50px 넓은 만큼만. 더 넓히면 칸에 막혀 배율이 어긋난다(플래닛랩스 8px).
  const EX = opt.endLab ? Math.floor(W * 0.055) : 0;
  const step = (W - L - R) / n, rot = step < 40 * (opt.K || 1), B = rot ? 58 : 44, BASE = H - B;   // opt.K: 폰에서 글씨가 커지는 배율(이익 그림만 넘긴다) — 반기 이름도 겹치면 세운다
  const cx = i => L + step * i + step / 2;
  const all = [];
  names.forEach((nm, j) => { if (vis(j)) pts.forEach((r, i) => { const v = opt.vals(i, j); if (v != null) all.push(v); }); });
  if (!all.length) return '';
  let lo, hi;
  if (opt.pct) {
    const rec = [];                                          // 최근 12칸의 값으로 가운데 띠를 잡는다(yoyMap)
    names.forEach((nm, j) => { if (vis(j)) for (let i = Math.max(0, n - 12); i < n; i++) { const v = opt.vals(i, j); if (v != null) rec.push(v); } });
    var M = opt.mg ? mgMap(opt.mgTop ? all.map(v => Math.min(v, opt.mgTop)) : all, opt.K && (Math.min(...all) >= -0.8 || all.filter(v => v < -0.6).length * 3 > all.length) ? -99 : -0.6) : yoyMap(all, opt.ycap ? rec.map(v => Math.min(v, opt.ycap * 0.93)) : rec); lo = M.lo; hi = M.hi;
  } else if (opt.log) {
    // 로그 축(실적 비교 · 회원님 12/10): 매출 차이가 큰 회사끼리 견줘도 작은 회사 선이 바닥에 깔리지 않게
    const pos = all.filter(v => v > 0);
    hi = niceMax(Math.max(...pos, 1)); lo = Math.pow(10, Math.floor(Math.log10(Math.min(...pos))));
  } else if (opt.net) {
    var NS = netSums(names, pts, vis, opt, step, FS), NT = netRange(NS, opt.K || 1, H - B - T); lo = NT.lo; hi = NT.hi;
  } else if (opt.stack) {
    // 누적 막대(회원님 12/12): 축은 분기마다 쌓은 합 — 양수는 위로, 음수(조정·상계)는 0 아래로 쌓는다
    let mx = 1, mn = 0;
    pts.forEach((r, i) => {
      let ps = 0, ng = 0;
      names.forEach((nm, j) => { if (!vis(j)) return; const v = opt.vals(i, j); if (v > 0) ps += v; else if (v < 0) ng += v; });
      mx = Math.max(mx, ps); mn = Math.min(mn, ng);
    });
    hi = niceMax(mx * 1.1); lo = mn < 0 ? -niceMax(-mn) : 0;   // 맨 위 합계 숫자 자리
  } else {
    const mx = Math.max(...all, 1), mn = Math.min(...all, 0);
    hi = niceMax(mx); lo = mn < 0 ? -niceMax(-mn) : 0;
  }
  const y = opt.pct ? (v => BASE - (BASE - T) * M.pos(v))
    : opt.log ? (v => BASE - (BASE - T) * (Math.log(Math.max(lo, Math.min(hi, v))) - Math.log(lo)) / (Math.log(hi) - Math.log(lo)))
    : (v => BASE - (BASE - T) * (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo));
  let body = opt.pct ? M.breaks.map(v => '<line x1="' + L + '" y1="' + y(v).toFixed(1) + '" x2="' + (W - R) + '" y2="' + y(v).toFixed(1) +
    '" style="stroke:rgba(255,255,255,.35);stroke-dasharray:4 4"/>').join('') : '';
  const ends = [];
  const placed = [];                                       // 적은 숫자의 자리 — 옆 칸·다른 선의 숫자와 겹치면 다른 자리를 찾는다
  const hit = (x, yy, w) => placed.some(q => Math.abs(q[0] - x) < (q[2] + w) / 2 + 1 && Math.abs(q[1] - yy) < FS + 1);
  const multi = names.filter((_, j) => vis(j)).length > 1;
  const LI = opt.K ? Math.max(...names.map((_, j) => vis(j) ? pts.reduce((a, r, i) => opt.vals(i, j) != null ? i : a, -1) : -1)) : n - 1;   // 이익률 그림의 마지막 기간 — 그 무렵까지 온 줄만 끝 이름표를 단다(위 막대 그림과 같게)
  if (opt.net) { const r = netBars(names, pts, opt, NS, { cx, y, step, n, FS }); body += r.body; ends.push(...r.ends); }
  else if (opt.stack) {
    // 막대 폭은 칸의 80%(최대 48) — 64% 는 가늘어 '시원찮다'(회원님 12/12). 부문 숫자는 **되도록 다** 적는다:
    // 가로로 안 들어가면 글씨를 9px 까지 줄이고, 그래도 안 되면 세로로 세운다(조각이 숫자 길이만큼 높을 때). 글씨 색은 조각 색의 밝기로
    // (밝은 조각엔 검정, 어두운 조각엔 흰색) + 얇은 테두리 — 어느 색 위에서도 읽히게. 맨 위 합계는 옆 합계와 겹칠 때만 한 줄 위로.
    const bw = Math.min(step * 0.8, 48), pa = new Array(n).fill(0), na = new Array(n).fill(0), IF = Math.min(FS - 2, 14);
    const lum = c => { const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(c || ''); if (!m) return 0.5;
      const [r, g, b] = [m[1], m[2], m[3]].map(h => parseInt(h, 16) / 255); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    names.forEach((nm, j) => {
      if (!vis(j)) return;
      const c = (opt.colors && opt.colors[j]) || SEG_COLORS[j % SEG_COLORS.length];
      const dark = lum(c) > 0.45, tf = dark ? '#0b0f14' : '#ffffff', ts = dark ? 'rgba(255,255,255,.35)' : 'rgba(0,0,0,.45)';
      let g = '<g class="sl" data-j="' + j + '">', li = -1, lm = 0, lv = 0;
      pts.forEach((r, i) => {
        const v = opt.vals(i, j);
        if (v == null || v === 0) return;
        let a;
        if (v > 0) { a = pa[i]; pa[i] += v; } else { a = na[i]; na[i] += v; }
        const ya = y(Math.max(a, a + v)), yb = y(Math.min(a, a + v)), h = Math.max(0.6, yb - ya), x = cx(i);
        g += '<rect data-q="' + esc(r[0]) + '" x="' + (x - bw / 2).toFixed(1) + '" y="' + ya.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) +
          '" rx="1.5" fill="' + c + '" style="stroke:#0b0f14;stroke-width:1"><title>' + esc(nm) + ' ' + r[0] + ' ' + opt.fmt(v) + '</title></rect>';
        const txt = opt.fmt(v), tw = f => txt.length * f * 0.58;
        let f = IF;
        while (f > 9 && (tw(f) > bw + 1 || h < f + 2)) f--;
        // 테두리(허연 번짐) 없이 맨글씨 — 조각 밝기로 고른 검정/흰색만으로 읽힌다(회원님 12/15 "흐림처리 별로").
        const st = 'font-weight:800;fill:' + tf + ';stroke:none;pointer-events:none';
        if (tw(f) <= bw + 1 && h >= f + 2)
          g += '<text data-q="' + esc(r[0]) + '" x="' + x.toFixed(1) + '" y="' + ((ya + yb) / 2 + f * 0.36).toFixed(1) + '" text-anchor="middle" style="font-size:' + f + 'px;' + st + '">' + txt + '</text>';
        else {
          let fv = Math.min(IF, Math.floor(bw - 2));        // 세로 — 글씨 높이는 막대 폭 안, 길이는 조각 높이 안
          while (fv > 9 && tw(fv) > h - 3) fv--;
          if (fv >= 9 && tw(fv) <= h - 3)
            g += '<text data-q="' + esc(r[0]) + '" transform="translate(' + (x + fv * 0.36).toFixed(1) + ',' + ((ya + yb) / 2).toFixed(1) + ') rotate(-90)" text-anchor="middle" style="font-size:' + fv + 'px;' + st + '">' + txt + '</text>';
          // 조각이 작아 못 적은 숫자 — 평소엔 숨기고 그 분기에 마우스를 올리면(폰은 누르면) 조각 옆에 띄운다(회원님 12/15)
          else g += '<text class="vn vh" data-q="' + esc(r[0]) + '" x="' + (x + bw / 2 + 4).toFixed(1) + '" y="' + ((ya + yb) / 2 + IF * 0.36).toFixed(1) +
            '" style="font-size:' + IF + 'px;font-weight:800;paint-order:stroke;stroke:#0b0f14;stroke-width:4px;fill:' + c + '">' + txt + '</text>';
        }
        li = i; lm = (ya + yb) / 2; lv = v;
      });
      body += g + '</g>';
      if (opt.endLab && li >= 0) ends.push({ y: lm, c, j, nm, v: lv });
    });
    // 맨 위 합계 — 글씨 크기는 모든 칸이 같게(가장 긴 숫자가 두 칸 안에 들게). 놓을 자리가 이미 적은 합계와 겹치면
    // 겹치지 않을 때까지 한 줄씩 올린다(막대 높이가 서로 달라 '한 칸 걸러 위로'로는 겹쳤다 — 반다이 343·358).
    const tots = pts.map((r, i) => pa[i] > 0 ? opt.fmt(pa[i]) : '');
    const ml = Math.max(...tots.map(t => t.length), 1), TF = Math.max(11, Math.min(FS, Math.floor(step * 1.8 / (ml * 0.6))));
    const boxes = [];
    pts.forEach((r, i) => {
      if (!tots[i]) return;
      const w = tots[i].length * TF * 0.6, x = cx(i);
      let yy = y(pa[i]) - 6;
      for (let k = 0; k < 6 && boxes.some(q => Math.abs(q[0] - x) < (q[2] + w) / 2 + 2 && Math.abs(q[1] - yy) < TF + 1); k++) yy -= TF + 1;
      boxes.push([x, yy, w]);
      body += '<text class="vn" x="' + x.toFixed(1) + '" y="' + yy.toFixed(1) + '" text-anchor="middle" style="font-size:' + TF +
        'px;font-weight:800;stroke:none;fill:#ffffff">' + tots[i] + '</text>';   // 합계도 테두리 없이(12/15)
    });
  }
  // 점 숫자 하나 — 실적 YoY 와 같은 자리 규칙: 기본은 점 위, 음수·위로 넘친 점은 점 아래. 막히면 반대쪽·한 칸 더. 자리가 없으면 안 적는다('').
  const putLab = (x, yy, v, c, q) => {
    const txt = opt.fmt(v), w = txt.length * FS * 0.6;
    const down = opt.pct && ((v < 0 && v >= lo) || v > hi);
    const o1 = FS * 0.77, o2 = FS * 1.46, o3 = FS * 1.85, o4 = FS * 2.54;
    const cand = (down ? [o2, -o1, o4, -o3] : [-o1, o2, -o3, o4]).map(o => yy + o).filter(t => t > 12 && t < BASE - 2);
    const ty = cand.find(t => !hit(x, t, w));
    if (ty == null) return '';
    placed.push([x, ty, w]);
    return '<text class="vn" data-q="' + esc(q) + '" x="' + x.toFixed(1) + '" y="' + ty.toFixed(1) + '" text-anchor="middle" style="font-size:' + FS + 'px;font-weight:800;' +
      'paint-order:stroke;stroke:#0b0f14;stroke-width:4px;stroke-linejoin:round;fill:' +   // 모든 선 그림 숫자에 어두운 테두리(12/9 가독성)
      (opt.pct && !multi && v < 0 ? '#5fb3ff' : c) + '">' + txt + '</text>';
  };
  const later = [], hid = [], fitL = [];   // hid: 규칙대로 안 적은 점 숫자 — 숨겨 두고 그 분기에 마우스를 올리면 보인다(회원님 12/15)
  if (!opt.stack && !opt.net) names.forEach((nm, j) => {
    if (!vis(j)) return;
    const c = (opt.colors && opt.colors[j]) || SEG_COLORS[j % SEG_COLORS.length];
    const ps = pts.map((r, i) => { const v = opt.vals(i, j); return v == null || (opt.log && v <= 0) ? null : [i, v]; }).filter(Boolean);
    if (!ps.length) return;
    let d = '', prev = null;
    ps.forEach(([i, v]) => { d += (prev !== null && i === prev + 1 ? 'L' : 'M') + cx(i).toFixed(1) + ',' + y(v).toFixed(1); prev = i; });
    body += '<g class="sl" data-j="' + j + '"><path d="' + d + '" fill="none" stroke="' + c + '" stroke-width="' + (opt.sw || 3) + '"/>';
    const lastP = ps[ps.length - 1];
    // 선이 맨 끝 분기 전에 끝나도(지역 숫자가 한 분기 늦게 오는 브로드컴 등) 이름표는 단다 — 높이는 그 선의 마지막 값(12/11 회원님)
    // 단 기준이 바뀌어 옛 이름이 끝난 그림(opt.marks)에서는 두 분기 넘게 앞서 끝난 선에 끝 이름표를 안 단다(오른쪽 끝에 옛 나라 이름이 쌓인다 — 범례에 있다)
    if (opt.endLab && !((opt.marks || opt.K) && lastP[0] < LI - 2)) ends.push({ y: y(lastP[1]), c, j, nm, v: lastP[1] });
    // 바닥에 깔린 작은 부문(축 높이의 4% 밑)은 숫자를 안 적는다 — 아래 분기 이름과 겹쳐 둘 다 안 읽혔다(에스티로더 '기타').
    const tiny = !opt.fit && !opt.pct && !opt.log && multi && Math.max(...ps.map(q => Math.abs(q[1]))) < (hi - lo) * 0.04;
    ps.forEach(([i, v]) => {
      const yy = y(v), x = cx(i);
      body += '<circle class="dot" data-q="' + esc(pts[i][0]) + '" cx="' + x.toFixed(1) + '" cy="' + yy.toFixed(1) + '" r="3.8" fill="' + c + '"><title>' +
        esc(nm) + ' ' + pts[i][0] + ' ' + opt.fmt(v) + '</title></circle>';
      if (tiny || (opt.label && !opt.label.has(j)) || (opt.lastOnly && i !== ps[ps.length - 1][0])) { hid.push({ j, i, v, x, yy, c }); return; }
      // lastOnly: 칸이 많으면 끝 숫자만   // 부문이 많으면 핵심 부문만 숫자를 적는다(선·점은 다 그린다)
      // 선이 많은 기준 바뀜 그림(opt.marks)은 숫자를 나중에 한꺼번에 — 맨 끝 분기 숫자부터 자리를 잡는다(실리콘투: 3Q26 '기타 국가' 1,361 이 빠졌다)
      if (opt.fit) { fitL.push({ j, i, v, x, yy, c }); return; }
      if (opt.marks) { later.push({ j, i, v, x, yy, c }); return; }
      const t = putLab(x, yy, v, c, pts[i][0]);
      if (t) body += t; else hid.push({ j, i, v, x, yy, c });
    });
    body += '</g>';
  });
  if (later.length) {
    const lastI = Math.max(...later.map(q => q.i));
    later.filter(q => q.i === lastI).sort((p, q) => q.v - p.v).concat(later.filter(q => q.i !== lastI))
      .forEach(q => { const t = putLab(q.x, q.yy, q.v, q.c, pts[q.i][0]); if (t) body += '<g class="sl" data-j="' + q.j + '">' + t + '</g>'; else hid.push(q); });
  }
  // 실적 비교(opt.fit) — 숫자를 선을 다 그린 뒤 맨 위에, 다른 숫자·선·점을 피한 자리에 적는다(회원님 12/22 캡처: 선이 숫자를 덮었다)
  const inX = (x, w) => opt.K ? Math.max(L - 4 + w / 2, Math.min(W - R + 6 - w / 2, x)) : x;       // 이익 그림 — 양 끝 칸의 넓은 숫자(-237%)가 눈금·오른쪽 이름표를 덮지 않게
  if (fitL.length) {
    fitLabs(fitL, { FS: FS * (opt.K || 1), BASE, pct: opt.pct, fmt: opt.fmt, X: opt.K && inX }).forEach(q => {
      if (q.t == null || (opt.far && q.i < n - 1 && Math.abs(q.t - q.yy) > opt.far)) { hid.push(q); return; }   // far: 제 점에서 이만큼 멀면 다른 점의 숫자로 읽힌다
      placed.push([q.lx, q.t, q.w]);
      body += '<g class="sl" data-j="' + q.j + '"><text class="vn" data-q="' + esc(pts[q.i][0]) + '" x="' + q.lx.toFixed(1) + '" y="' + q.t.toFixed(1) +
        '" text-anchor="middle" style="font-size:' + FS + 'px;font-weight:800;paint-order:stroke;stroke:#0b0f14;stroke-width:4px;stroke-linejoin:round;fill:' +
        q.c + '">' + opt.fmt(q.v) + '</text></g>';
    });
  }
  // 숨긴 숫자의 자리 — 보이는 숫자와 같은 칸의 다른 숨긴 숫자를 피해서. 자리가 없으면 점 바로 위(그 분기만 잠깐 보이니 괜찮다).
  if (hid.length) {
    const hp = [];
    hid.sort((p, q) => p.i - q.i || p.yy - q.yy).forEach(q => {
      const txt = opt.fmt(q.v), w = txt.length * FS * 0.6, x = inX(q.x, w * (opt.K || 1));
      const down = opt.pct && ((q.v < 0 && q.v >= lo) || q.v > hi);
      const o1 = FS * 0.77, o2 = FS * 1.46, o3 = FS * 1.85, o4 = FS * 2.54;
      const cand = (down ? [o2, -o1, o4, -o3] : [-o1, o2, -o3, o4]).map(o => q.yy + o).filter(t => t > 12 && t < BASE - 2);
      // 다른 숨긴 숫자는 같은 칸뿐 아니라 옆 칸 것과도 안 겹치게 — 한 줄을 강조하면 그 줄 숨긴 숫자가 한꺼번에 뜬다
      const near = t => hp.some(z => Math.abs(z[2] - x) < (z[3] + w) / 2 + 2 && Math.abs(z[1] - t) < FS + 1);
      const ty = cand.find(t => !hit(x, t, w) && !near(t)) ?? cand.find(t => !near(t)) ?? cand[0] ?? q.yy - o1;
      hp.push([q.i, ty, x, w]);
      body += '<g class="sl" data-j="' + q.j + '"><text class="vn vh" data-q="' + esc(pts[q.i][0]) + '" x="' + x.toFixed(1) + '" y="' + ty.toFixed(1) +
        '" text-anchor="middle" style="font-size:' + FS + 'px;font-weight:800;paint-order:stroke;stroke:#0b0f14;stroke-width:4px;stroke-linejoin:round;fill:' +
        (opt.pct && !multi && q.v < 0 ? '#5fb3ff' : q.c) + '">' + txt + '</text></g>';
    });
  }
  if (ends.length) {
    // 이름표 자리에 안 들어가면: 글씨를 조금 줄이고(최소 13px) → 그래도 길면 **두 줄로 내린다**(회원님 12/11 — '…'로 자르지 말 것).
    const ex = W - R + 8, room = (R - 8 + EX - 2) / (opt.K || 1);
    const wid = (s, f) => [...s].reduce((a, ch) => a + (ch.charCodeAt(0) > 0x2e80 ? f : f * (!opt.K ? 0.6 : /[MWmw]/.test(ch) ? 0.92 : /[A-Z]/.test(ch) ? 0.72 : 0.6)), 0);   // 이익 그림은 큰 영문 글자를 넓게 잰다(칸 밖으로 나갔다)
    const split2 = (s, f, word) => {                         // 두 줄로 — word 면 띄어쓰기·가운뎃점·괄호 자리에서만, 아니면 아무 글자 사이
      const cuts = [];
      for (let i = 1; i < s.length; i++) if (!word || /[\s·&(（/,]/.test(s[i]) || /[\s·&/,)）]/.test(s[i - 1])) cuts.push(i);
      let best = null;
      for (const i of cuts) {
        const a = s.slice(0, i).trim(), b = s.slice(i).trim();
        if (!a || !b || wid(a, f) > room || wid(b, f) > room) continue;
        const sc = Math.max(wid(a, f), wid(b, f));
        if (!best || sc < best[2] - 0.5) best = [a, b, sc];
      }
      return best && [best[0], best[1]];
    };
    const fit = nm => {
      for (let f = FS; f >= 13; f--) if (wid(nm, f) <= room) return { L: [nm], f };
      // 낱말 중간('인프라 소 / 프트웨어')에서 끊지 않는다 — 낱말 자리로 먼저 다 해 보고, 안 될 때만 글자 사이
      for (let f = FS; f >= 12; f--) { const two = split2(nm, f, true); if (two) return { L: two, f }; }
      // 이익 그림은 세 줄이 되더라도 낱말째 — 줄 수가 가장 적은 글씨로(폰에서 「중국 이커 / 머스 그룹」·「서비스(AW / S)」로 끊겼다)
      let bits = opt.K ? nm.match(/[(（]?[^\s·&,/(（]+[\s·&,/]*/g) || [nm] : [...nm], best = null;
      if (bits.join('') !== nm) bits = [nm];
      if (opt.K) for (let f = FS; f >= 12; f--) {
        if (bits.some(b => wid(b.trim(), f) > room)) continue;
        const ls = [''];
        bits.forEach(b => { if (ls[ls.length - 1] && wid((ls[ls.length - 1] + b).trim(), f) > room) ls.push(''); ls[ls.length - 1] += b; });
        if (!best || ls.length < best.L.length) best = { L: ls.map(x => x.trim()), f };
      }
      if (best) return best;
      for (let f = FS; f >= 12; f--) { const two = split2(nm, f, false); if (two) return { L: two, f }; }
      const f = 12; let a = '', i = 0;                       // 그래도 안 되면 두 줄을 꽉 채워 쓴다(자르지 않는다)
      const ch = bits.flatMap(t => wid(t, f) > room ? [...t] : [t]); const lines = [''];
      for (const c of ch) { if (wid(lines[lines.length - 1] + c, f) > room && lines[lines.length - 1] && !(opt.K && c === ')')) lines.push(''); lines[lines.length - 1] += c; }
      return { L: lines, f };
    };
    ends.forEach(e => { const r = fit(e.nm); e.L = r.L; e.f = r.f; e.h = r.L.length * (r.f + 2) * (opt.K || 1); });
    if (opt.K) {                                           // 이익 그림 — 이름표가 다 안 들어가면(폰은 글씨가 커서 자주) 작은 사업부부터 뺀다(이름은 범례에 있다)
      const rk = ends.slice().sort((a, b) => opt.rank(a.j) - opt.rank(b.j));
      while (rk.length > 1 && ends.reduce((a, e) => a + e.h + 2, 0) > BASE - T) ends.splice(ends.indexOf(rk.shift()), 1);
    }
    ends.sort((a, b) => a.y - b.y);
    // 가운데(e.y)가 선 끝 높이. 겹치면 아래로 밀고, 바닥을 넘으면 위로 되민다.
    for (let k = 1; k < ends.length; k++) ends[k].y = Math.max(ends[k].y, ends[k - 1].y + (ends[k - 1].h + ends[k].h) / 2 + 2);
    const last = ends[ends.length - 1], over = last.y + last.h / 2 - (BASE - 2);
    if (over > 0) { last.y -= over; for (let k = ends.length - 2; k >= 0; k--) ends[k].y = Math.min(ends[k].y, ends[k + 1].y - (ends[k].h + ends[k + 1].h) / 2 - 2); }
    if (opt.K) ends.forEach((e, k) => { e.y = Math.max(e.y, k ? ends[k - 1].y + (ends[k - 1].h + e.h) / 2 + 2 : e.h / 2 + 2); });        // 맨 위 이름표가 그림 위로 잘렸다(폰의 세 줄 이름)
    body += ends.map(e => {
      const y0 = e.y - e.h / 2 + e.f * 0.85 * (opt.K || 1);
      return '<text class="vn sl" data-j="' + e.j + '" x="' + ex + '" y="' + y0.toFixed(1) + '" style="font-size:' + e.f +
        'px;font-weight:800;paint-order:stroke;stroke:#0b0f14;stroke-width:4px;fill:' + e.c + '"><title>' + esc(e.nm) + '</title>' +
        e.L.map((s, i) => '<tspan x="' + ex + '"' + (i ? ' dy="' + (e.f + 2) * (opt.K || 1) + '"' : '') + '>' + esc(s) + '</tspan>').join('') + '</text>';
    }).join('');
  }
  // 기준 바뀐 자리(opt.marks: [[분기, 이름]]) — 그 분기 왼쪽 칸막이에 점선, 위에 사건 이름(회원님 12/14 — 날짜 + 사건 이름)
  // 이름은 점선 오른쪽에 — 다음 점선·그림 끝에 걸리면 왼쪽에, 그래도 겹치면 한 줄 위에(우시앱텍 4Q24·1Q25 이 붙어 있다, 12/17).
  (opt.marks || []).forEach(([lab]) => {
    const i = pts.findIndex(r => r[0] === lab);
    if (i <= 0) return;
    const x = (cx(i) - step / 2).toFixed(1);
    body += '<line x1="' + x + '" y1="' + (T - 18) + '" x2="' + x + '" y2="' + BASE + '" style="stroke:rgba(255,255,255,.55);stroke-width:1.5;stroke-dasharray:5 4;pointer-events:none"/>';
  });
  if (MS && !MK) body += MS.spots.map(([x, dy, an, nm]) => '<text x="' + x.toFixed(1) + '" y="' + (T - dy) + '" text-anchor="' + an +
    '" style="font-size:' + AX + 'px;font-weight:700;fill:#cfd8e3;paint-order:stroke;stroke:#0b0f14;stroke-width:4px">' + esc(nm) + '</text>').join('');
  if (MK) body += MK.body;
  let ticks = opt.pct ? M.ticks : opt.net ? NT.ticks : (lo < 0 ? [lo, 0, hi] : [0, hi / 2, hi]);
  if (opt.log && !opt.pct) {                               // 1·2·5 눈금 — 너무 많으면 10배 눈금만
    ticks = [];
    for (let e = lo; e <= hi * 1.0001; e *= 10) [1, 2, 5].forEach(m => { if (e * m <= hi * 1.0001) ticks.push(e * m); });
    if (ticks.length > 7) ticks = ticks.filter(v => Math.abs(Math.log10(v) % 1) < 1e-9);
    if (!ticks.includes(hi)) { ticks = ticks.filter(v => y(v) - y(hi) > AX + 2); ticks.push(hi); }   // 100,000 과 120,000 이 겹쳐 찍혔다(12/22)
  }
  const tk = v => opt.pct ? pcN(v) : opt.net ? NT.fmt(v) : fmtN(v);
  const TF = opt.K ? Math.min(AX, ...ticks.map(v => Math.floor((L - 10) / netEm(tk(v)) / opt.K))) : Math.min(AX, ...ticks.map(v => axF(tk(v), L, AX)));   // 폰에서 눈금 앞이 잘려 -357% 가 357% 로 보였다 — 이익 그림은 자리에 맞춰 줄인다
  const axis = ticks.map(v =>
    '<line class="' + (v === 0 && (lo < 0 || opt.pct) ? 'fzero' : 'fz') + '" x1="' + L + '" y1="' + y(v).toFixed(1) + '" x2="' + (W - R) +
    '" y2="' + y(v).toFixed(1) + '"/><text class="fx" x="' + (L - 8) + '" y="' + (y(v) + 5).toFixed(1) +
    '" text-anchor="end" style="font-size:' + TF + 'px">' + tk(v) + '</text>').join('');
  const xlab = pts.map((r, i) => {
    const sep = (i > 0 && /^1[QH]/.test(r[0])) ? '<line x1="' + (cx(i) - step / 2).toFixed(1) + '" y1="' + (BASE + 3) + '" x2="' +
      (cx(i) - step / 2).toFixed(1) + '" y2="' + (H - 2) + '" style="stroke:rgba(255,255,255,.22);stroke-width:1"/>' : '';
    const t = rot
      ? '<text class="fx' + (i === n - 1 ? ' now' : '') + '" transform="translate(' + (cx(i) + 4).toFixed(1) + ',' + (BASE + 8) +
        ') rotate(-90)" text-anchor="end" style="font-size:' + AX + 'px' + uvS(r[0]) + '">' + r[0] + uvQ(r[0]) + '</text>'
      : '<text class="fx' + (i === n - 1 ? ' now' : '') + '" x="' + cx(i).toFixed(1) + '" y="' + (BASE + 20) +
        '" text-anchor="middle" style="font-size:' + AX + 'px' + uvS(r[0]) + '">' + r[0] + uvQ(r[0]) + '</text>';
    return sep + t;
  }).join('');
  return '<div class="finbox"><svg viewBox="0 0 ' + (W + EX) + ' ' + H + '" class="finsvg' + (EX ? ' endlab" style="--k:' + ((W + EX) / W).toFixed(4) : '') +
    '" data-n="' + n + '"' + qAttr(pts.map(r => r[0]), L, step) + '>' + qBand(BASE) + axis + body + xlab + axHit(pts.map(r => r[0]), L, step, BASE, B) + '</svg></div>';
}
function segRender(id) {
  if (SEGR[id].sg.sop) return sopRender(id);
  const { sg, names, pts, cur, tag, off } = SEGR[id], offY = SEGR[id].offY || (SEGR[id].offY = new Set());
  SEG_UVSET = (sg.uv && sg.uv.length) ? new Set(sg.uv) : null;
  const has = j => pts.some(r => r[j + 1] != null);
  const vis = j => has(j) && !off.has(j);
  const allV = pts.flatMap(r => r.slice(1).filter(v => v != null));
  const usdLike = sg.usd || cur === 'USD';   // 미국 회사(달러 그대로)도 같은 기준 — 12/21
  const usdBig = usdLike && Math.max(...pts.map(r => r.slice(1).reduce((x, v) => x + (v > 0 ? v : 0), 0)), 0) >= BIL_USD;   // 분기 합 100억 달러↑ 는 bil(실적 그림과 같은 기준, 12/21)
  const U = sg.kpi ? { div: 1, ko: sg.unit || '' } :
    usdLike ? (usdBig ? { div: 1e9, ko: 'bil USD' } : { div: 1e6, ko: 'mil USD' }) : unitFor(Math.max(...allV.filter((v, k) => true), 1), cur);
  // sg.ci: 이름마다 색 번호(때가 안 겹치는 옛·새 이름은 같은 색을 나눠 쓴다 — 실리콘투 15개 지역) · sg.marks: 기준 바뀐 자리 점선
  const colors = sg.ci ? sg.ci.map(k => SEG_COLORS[k % SEG_COLORS.length]) : null, marks = sg.marks || null;
  // 큰 부문 하나가 축을 다 먹어 작은 부문 셋 넘게가 바닥에 깔리면(우시앱텍: 화학 14,000 · 나머지 1,500 밑 — 숫자가 뭉개졌다, 회원님 12/17)
  // 위 그림엔 작은 부문 숫자를 숨긴다(선·점은 그대로, 마우스 올리면 숫자). 따로 「작은 부문만」 그림은 안 그린다(12/21).
  const stk = (SEGSTK || sg.fy) && sg.ax !== '수주' && !sg.kpi;
  let small = null;
  if (!stk && !sg.pctv && !sg.kpi) {
    const vj = names.map((_, j) => j).filter(vis), mxj = j => Math.max(...pts.map(r => r[j + 1] || 0));
    const big = Math.max(0, ...vj.map(mxj)), sm = vj.filter(j => mxj(j) < big * 0.25);
    if (sm.length >= 3 && sm.length < vj.length) small = new Set(sm);
  }
  const vTop = (i, j) => pts[i][j + 1] == null ? null : pts[i][j + 1] / U.div;
  const top = segLines(names, pts, vis, { vals: vTop, fmt: sg.pctv ? pcN : fmtN, pct: !!sg.pctv, mg: !!sg.pctv, endLab: true, colors, marks, fit: !!sg.fit && !stk,   // sg.fit: 숫자를 겹치지 않는 자리에 다 적는다(휴젤 지역, 12/23)
    label: small ? new Set(names.map((_, j) => j).filter(j => !small.has(j))) : null,
    stack: stk });   // 수주·수주잔고는 더하면 뜻이 없다 — 선 그대로
  // 예전엔 바로 밑에 「OO 뺀 나머지」·「작은 부문만」 그림을 한 번 더 그렸다(12/17). 회원님 12/21: "작은 부분만 이런 건 굳이 안 보여줘도 돼 —
  // 원하면 범례 눌러 가면서 알아서 볼 거니까". 이제 그림은 하나만. 큰 줄을 범례로 끄면 축이 다시 잡혀 작은 줄 숫자도 다 보인다.
  const zoom = '';
  // 전년 같은 기간과 견준 성장률 — 분기 회사는 4칸, 반기 회사는 2칸 전. 앞 기간이 없거나 0 이하면 비운다.
  // 전년 같은 분기·반기를 **이름으로** 찾는다(3Q26 -> 3Q25). 칸 수로 세면 빈 분기가 있는 회사에서 엉뚱한 칸과 견준다.
  // 그림은 1Q18 부터지만 2017년 값(sg.pts 전체)으로 1Q18 의 YoY 도 낸다.
  const back = pts.some(r => /H/.test(r[0])) ? 2 : 4;
  const byLab = {};
  (sg.names === names ? (sg.pts || []) : []).concat(pts).forEach(r => { byLab[r[0]] = r; });
  const prevLab = l => { const m = /^(\d[QH]|FY)(\d\d)$/.exec(l); return m ? m[1] + String(+m[2] - 1).padStart(2, '0') : null; };
  // sg.yoyo: 기준을 바꿔 다시 쓴 해는 회사가 같은 기준으로 낸 전년비를 그대로(없으면 null — 다른 기준끼리 나누지 않는다, 우시앱텍 테스트 2025)
  const yoy = (i, j) => { const o = sg.yoyo && sg.yoyo[names[j]];
    if (o && pts[i][0] in o) return o[pts[i][0]];
    const a = pts[i][j + 1], pr = byLab[prevLab(pts[i][0])], b = pr ? pr[j + 1] : null;
    return (a != null && b != null && b > 0) ? a / b - 1 : null; };
  const pcS = pcN;
  // **부문이 넷을 넘으면 성장률 숫자는 매출을 끄는 핵심 셋만**(회원님 11/04: "숫자가 너무 많아 지저분하면 키팩터 2~3개만").
  // 핵심 = 보이는 부문 중 최근 네 분기 매출 합이 큰 셋. 범례로 끄고 켜면 남은 것 중에서 다시 고른다. 나머지는 선·점만(짚으면 숫자).
  // 성장률 그림은 범례를 따로 둔다(회원님 12/15: "매출은 있더라도 YoY 는 끄게") — 매출 그림과 따로 끄고 켠다
  const visY = j => has(j) && !offY.has(j);
  const visJ = names.map((_, j) => j).filter(visY);
  let label = null;
  // 기준이 바뀌어 옛·새 이름이 이어지는 그림은 이름 수가 아니라 **한 기간에 같이 그려지는 선 수**로 센다(론자: 이름 10개, 동시에는 4개 이하 — 12/22)
  const conc = marks ? Math.max(0, ...pts.map((r, i) => visJ.filter(j => yoy(i, j) != null).length)) : visJ.length;
  if (conc > 4) {
    const recent = j => pts.slice(-4).reduce((a, r) => a + (r[j + 1] || 0), 0);
    // 개수는 정하지 않는다 — 큰 순으로 담다가 합이 매출의 70% 를 넘으면 멈춘다(한 부문이 70% 면 하나, 고르게 나뉘면 셋까지).
    // 그래도 매출의 20% 넘는 부문은 빠뜨리지 않는다.
    const srt = visJ.sort((a, b) => recent(b) - recent(a)), tot = srt.reduce((a, j) => a + Math.max(0, recent(j)), 0) || 1;
    label = new Set();
    let acc = 0;
    for (const j of srt) {
      const sh = Math.max(0, recent(j)) / tot;
      if ((acc < 0.7 && label.size < 3) || sh >= 0.2) { label.add(j); acc += sh; }
    }
  }
  const bot = sg.noYoY ? '' : segLines(names, pts, visY, { vals: yoy, fmt: pcS, pct: true, H: 300, label, endLab: true, colors, marks, fit: !!sg.fit, ycap: sg.ycap });   // sg.ycap: 가운데 띠의 위 끝(밑이 작아 +300% 가 잦은 줄이 있을 때) · noYoY: 값이 이미 증가율인 지표(12/15)
  const ax = esc(sg.ax || '사업부');
  // 수주 지표(수주고·수주잔고·RPO)는 '…별 매출'이 아니다 — 제목을 따로 단다.
  const ttl = sg.kpi ? esc(sg.ttl || '운영 지표') : sg.ax === '수주' ? '수주 · 수주잔고' : ax + '별 매출' + (sg.fy ? ' (연간)' : '');
  const ttlY = sg.kpi ? esc(sg.ttl || '운영 지표') + ' 증가율 (YoY)' : sg.ax === '수주' ? '수주 · 수주잔고 성장률 (YoY)' : ax + '별 매출 성장률 (' + (sg.fy ? '연간 ' : '') + 'YoY)';
  // 범례 — 매출 그림 밑(k='')과 성장률 그림 밑(k='y')에 하나씩. 누르면 그 그림의 선만 끄고 켠다.
  const leg = (o, k) => '<div class="finlegend">' + names.map((nm, j) => !has(j) ? '' :
    '<span class="lg seglg' + (o.has(j) ? ' off' : '') + '" data-sid="' + id + '" data-k="' + k + '" data-j="' + j + '" style="--c:' +
    (colors ? colors[j] : SEG_COLORS[j % SEG_COLORS.length]) + '">' + esc(nm) + '</span>').join('') + '</div>';
  // 누적 막대 단추 — 사업부·지역 매출 그림마다 제목 바로 위, 그림 밖 따로 한 줄(회원님 1/2: 캡처에 안 들어오게, 모든 회사). 켜면 두 그림·모든 회사에 같이 켜진다.
  const stkB = sg.ax === '수주' || sg.kpi || sg.fy || sg.pctv || names.filter((_, j) => has(j)).length < 2 ? '' :
    '<div class="fintools segtools"><button type="button" class="cmpb' + (SEGSTK ? ' on' : '') + '" data-ft="stk">' + (SEGSTK ? '꺾은선으로 보기' : '누적 막대로 보기') + '</button></div>';
  return stkB + '<div class="finhead sub">' + ttl + (tag ? ' <span class="now">' + esc(tag) + '</span>' : '') +
    (sg.noUnit ? '</div>' : '<span class="dim">(단위: ' + esc(U.ko) + (sg.unitNote ? ' · ' + esc(sg.unitNote) : '') +
    (sg.cov ? ' · 총매출의 ' + sg.cov + '%' + (sg.cov > 105 ? ' — 부문끼리 주고받은 것 포함' : '') : '') + ')</span></div>') +   // noUnit: 제목에 YoY 라고 적힌 그림(메타 광고, 12/23)
    top + leg(off, '') + zoom +
    (bot ? '<div class="finhead sub">' + ttlY + '</div>' + bot : '') +
    (bot ? leg(offY, 'y').slice(0, -6) : '<div class="finlegend">') +
    (SEG_UVSET && pts.some(r => SEG_UVSET.has(r[0])) ? '<span class="src" style="font-size:15px"><span style="color:#f0a030">? 붙은 분기는 검산 안 된 값(원문과 총매출이 안 맞음)</span></span>' : '') + '</div>';
}
/* ── 사업부별 이익 · 이익률(회원님 12/24) ─────────────────────────────
   "사업부별 OP (누적막대로 보면 쉬운듯) 랑 OPM (이건 꺾은선으로 추이를 보게)" — 매출·성장률 그림 바로 밑에 둘.
   ① 이익 = 누적 막대(적자는 0 아래로) ② 이익률 = 꺾은선. 자료는 D.sop[종목] = { names, pts, m(이익률 %), b(이익 종류), ci, marks } — 없으면 안 그린다.
   범례·날짜 줄 끌기·한 줄 강조·분기 짚기·mil USD 는 옆 그림과 같은 길(SEGR · segLines · .segwrap)을 탄다. */
const sopMg = b => /이익$/.test(b) ? b + '률' : b + ' 마진';              // 영업이익률 · 매출총이익률 · 조정 EBITDA 마진
// 부문 이름이 곳 이름인가 — 지역 그림 자료에 브랜드가 섞여 있다(브링커 「칠리스 레스토랑」·「마지아노스 레스토랑」이 지역별로 적혔다)
const SOP_MORE = ['#8796A5', '#B5794A', '#3D6BE0', '#2E9E5B', '#D946EF', '#9C9A3E'];   // 열 색이 다 찬 회사(인텔 「기타」가 주력 사업과 같은 파랑이었다)에만 더 꺼내 쓴다
const SOP_PLACE = /국내|해외|본토|지역|시장|남[부미]|북[부미]|[동서중]부|북동|동북|남동|동남|북서|서북|남서|서남|화[동남북중]|[북중남]미|미[국주]|구미|아메리카|멕시코|캐나다|브라질|칠레|콜롬비아|페루|아르헨|우루과이|에콰도르|과테말라|파나마|파라과이|볼리비아|온두라스|카리브|플로리다|텍사스|대서양|마운틴|애틀랜틱|유럽|영국|독일|프랑스|이탈리아|스페인|네덜란드|스위스|벨기에|아일랜드|러시아|우크라이나|카자흐|우즈베|아르메니아|튀르키예|이집트|가봉|아프리카|코트디부|기니|나이지리아|중동|이스라엘|EME|AP[AEJM]|아시아|아[태세]|태평양|오세아니아|호주|뉴질랜드|일본|중국|중화|홍콩|마카오|대만|한국|인도|파키스탄|방글라데시|알제리|태국|싱가포르|말레이|베트남|필리핀|산둥|독립국/;
function sopChart(key, cur0, freq) {
  const s = usdSeg(D.sop && D.sop[key], cur0);
  if (!s || !(s.names || []).length) return '';
  // 지역이 보고 부문인 회사(애플·아식스)는 이름이 지역 그림 쪽에 있다 — 제목도 「지역별」, 차례·색도 지역 그림과 같게
  const nmOf = o => ((o && o[key]) || {}).names || [], cnt = a => s.names.filter(n => a.includes(n)).length;
  const geo = cnt(nmOf(D.geo)) > cnt(nmOf(D.seg)), place = s.names.filter(n => SOP_PLACE.test(n)).length * 2 >= s.names.length, src = (geo ? D.geo : D.seg) || {}, base = nmOf(src), bci = (src[key] || {}).ci;
  const at = s.names.map((n, j) => { const i = base.indexOf(n); return i < 0 ? base.length + j : i; });
  const ord = s.names.map((_, j) => j).sort((a, b) => at[a] - at[b]), names = ord.map(j => s.names[j]);
  const ci = ord.map(j => !geo && s.ci && s.ci[j] != null ? s.ci[j] : bci && at[j] < base.length ? bci[at[j]] : at[j]);
  const pick = r => [r[0]].concat(ord.map(j => r[j + 1] == null ? null : r[j + 1])), mBy = {};
  // 매출이 거의 없는 분기의 이익률(콰이쇼우 해외 1Q21 -119,132%)은 뜻이 없고 축만 뭉갠다 — ±1,000% 를 넘으면 점을 안 찍는다(손익 금액은 위 그림에 있다)
  (s.m || []).forEach(r => { mBy[r[0]] = pick(r).map((v, k) => k && Math.abs(v) > 1000 ? null : v); });
  const all = (s.pts || []).filter(r => labFrom18(r[0]) && r.slice(1).some(v => v != null)).map(pick);
  // 색은 매출 그림과 같다. 다만 이름이 많은 회사는 거기서 두 이름이 한 색을 나눠 쓰는데(가네카 「영양 솔루션」·「기타」), 이익 그림에 둘이 같은 때 나오면
  // 어느 선인지 못 가른다(2,830곳 가운데 42곳) — 그럴 때만 작은 쪽을 빈 색으로 옮긴다(그 사업부만 매출 그림과 색이 달라진다)
  const col = ci.map(k => SEG_COLORS[k % SEG_COLORS.length]), amt = j => all.reduce((a, r) => a + Math.abs(r[j + 1] || 0), 0), nb = j => names.map((_, k) => k).filter(k => k !== j && all.some(r => r[j + 1] && r[k + 1]));
  names.map((_, j) => j).sort((a, b) => amt(b) - amt(a)).forEach((j, n, O) => {
    if (!nb(j).some(k => O.indexOf(k) < n && col[k] === col[j])) return;
    const c = SEG_COLORS.concat(SOP_MORE).find(c => !nb(j).some(k => col[k] === c));
    if (c) col[j] = c;
  });
  // 본사 비용·조정은 막대에 안 담는다 — 그래서 합계가 회사 이익과 다르다고 범례 끝에 적는다. 다만 부문 합이 곧 회사 영업이익인 곳(아마존·마이크로소프트,
  // 여섯에 하나쯤)은 뺄 본사 몫이 없으니 안 적는다. 매출총이익도 안 적는다(본사 비용은 매출총이익 아래에서 빠진다)
  const OP = {}; ((D.fin && D.fin[key] || {}).points || []).forEach(p => { OP[p[0]] = p[2]; });
  const opAt = l => { const m = /^([12])H(\d\d)$/.exec(l), q = m && [m[1] * 2 - 1, m[1] * 2].map(k => OP[k + 'Q' + m[2]]); return OP[l] != null || !m ? OP[l] : q[0] != null && q[1] != null ? q[0] + q[1] : null; };
  const chk = (D.sop[key].pts || []).filter(r => r.slice(1).some(v => v != null) && opAt(r[0]) != null).slice(-8)      // 달러로 바꾸기 전 값끼리
    .map(r => Math.abs(r.slice(1).reduce((a, v) => a + (v || 0), 0) - opAt(r[0])) <= 0.02 * Math.abs(opAt(r[0])));
  const hq = !/매출총이익/.test(s.b) && chk.filter(x => x).length * 2 <= chk.length;
  // 분기 회사인데 부문 이익은 반기에만 내는 곳 — 그 그림만 반기 축으로(실적 그림의 분기를 반기로 바꿔 같은 기간). 섞여 오면 둘로 나눈다.
  return ['Q', 'H'].map(k => {
    const pts = all.filter(r => (qIx(r[0]) || { k: 'Q' }).k === k).slice(-40);
    if (pts.length < 2) return '';
    const ax = SEG_AXIS;
    if (k === 'H' && ax) SEG_AXIS = ax.map(qIx).filter(q => q && (q.k === 'H' || q.i % 2)).map(q => qLab('H', q.k === 'H' ? q.i : (q.i - 1) / 2));
    const rows = onAxis(pts, names.length); SEG_AXIS = ax;
    const marks = (s.marks || []).filter(m => rows.findIndex(r => r[0] === m[0]) > 0);       // 이 그림에 없는 분기의 점선은 이름 자리도 안 비운다
    const sg = { sop: 1, usd: s.usd, col, marks: marks.length ? marks : null, b: s.b || '부문이익', ax: (k === 'H' && freq === 'Q' ? '반기 ' : '') + (s.ax || (geo && place ? '지역' : '사업부')), hq,
      mr: rows.map(r => mBy[r[0]] || [r[0]]) };
    return segDraw(sg, names, rows, s.usd ? 'USD' : cur0, '');
  }).join('');
}
function sopRender(id) {
  const { sg, names, pts, cur, off } = SEGR[id], offY = SEGR[id].offY || (SEGR[id].offY = new Set()), mr = sg.mr, K = netK();
  SEG_UVSET = null;
  const has = j => pts.some(r => r[j + 1] != null), hasY = j => mr.some(r => r[j + 1] != null);
  const vis = j => has(j) && !off.has(j), visY = j => hasY(j) && !offY.has(j);
  const colors = sg.col, marks = sg.marks;
  const rank = j => pts.slice(-4).reduce((a, r) => a + Math.abs(r[j + 1] || 0), 0);
  // 단위 — 합이 아니라 **가장 큰 조각**으로 고른다(적자도 크기로): 시(SE)는 합이 10억 달러를 넘어도 조각은 몇 억이라 bil 이면 죄다 0.2·0.3 이 된다.
  // mil 로 적은 숫자가 막대 안에 가로로 드는 데까지 mil — 분기 그림은 칸이 좁아 세 자리까지(10억부터 bil), 반기 그림은 넓어 매출 그림(unitFor)대로 간다.
  const one = Math.max(1, ...pts.map(r => Math.max(...r.slice(1).map(v => Math.abs(v || 0))))), H = /H/.test(pts[0][0]);
  const bil = one >= (cur === 'USD' ? BIL_USD : !H ? 1e9 : 1e11);
  const U = cur === 'KRW' ? (one >= 1e12 ? { div: 1e12, ko: '조 원' } : { div: 1e8, ko: '억 원' }) : !H && one >= 1e13 ? { div: 1e12, ko: 'tril ' + cur }
    : { div: bil ? 1e9 : 1e6, ko: (bil ? 'bil ' : 'mil ') + cur };       // 다섯 자리는 칸에 안 든다(포스코 28,035억 — 실적 차트처럼 1조부터 조 원 · 에코페트롤 11,878 bil COP)
  const top = segLines(names, pts, vis, { vals: (i, j) => pts[i][j + 1] == null ? null : pts[i][j + 1] / U.div, fmt: netN, net: 1, endLab: true, colors, marks, K, rank,
    // 말풍선 — 이익 옆에 그 분기 흑자 더미에서 차지하는 몫(이익 비중). 적자 조각에는 안 붙인다
    tip: (i, j) => { const v = pts[i][j + 1], p = pts[i].slice(1).reduce((a, x) => a + (x > 0 ? x : 0), 0);
      return fmtN(v / U.div) + (v > 0 && p > v ? ' · 이익 비중 ' + pcN(v / p) : ''); } });
  // 이익률 — 한 분기에 넷이 넘게 겹치면 성장률 그림처럼 핵심 셋만 숫자를 적는다(핵심 = 그 무렵 네 분기 이익이 큰 줄. 최근부터 거슬러 고르고,
  // 옛 기준 이름만 있는 분기에서는 그때의 큰 줄을 더 넣는다). 나머지는 짚으면 보인다
  const J = names.map((_, j) => j).filter(visY);
  let label = null;
  if (mr.some(r => J.filter(j => r[j + 1] != null).length > 4)) {
    label = new Set();
    for (let i = mr.length - 1; i >= 0; i--) {
      const w = j => pts.slice(Math.max(0, i - 3), i + 1).reduce((a, r) => a + Math.abs(r[j + 1] || 0), 0);
      const here = J.filter(j => mr[i][j + 1] != null).sort((a, b) => w(b) - w(a));
      for (const j of here) if (here.filter(x => label.has(x)).length < 3) label.add(j);
    }
  }
  const bot = segLines(names, pts, visY, { vals: (i, j) => mr[i][j + 1] == null ? null : mr[i][j + 1] / 100, fmt: pcN, pct: true, mg: true, mgTop: 1, H: 360,
    label, fit: true, far: 42 * K, endLab: true, colors, marks, K, rank });
  const leg = (o, k, on, end) => '<div class="finlegend">' + names.map((nm, j) => !on(j) ? '' :
    '<span class="lg seglg' + (o.has(j) ? ' off' : '') + '" data-sid="' + id + '" data-k="' + k + '" data-j="' + j + '" style="--c:' + colors[j] + '">' + esc(nm) + '</span>').join('') + (end || '') + '</div>';
  return '<div class="finhead sub">' + esc(sg.ax) + '별 ' + esc(sg.b) + '<span class="dim">(단위: ' + esc(U.ko) + ')</span></div>' + top +
    leg(off, '', has, sg.hq ? '<span class="src">합계는 본사 비용·조정 제외</span>' : '') +
    (bot ? '<div class="finhead sub">' + esc(sg.ax) + '별 ' + esc(sopMg(sg.b)) + '</div>' + bot + leg(offY, 'y', hasY) : '');
}
/* 이익 누적 막대 — 매출 누적 막대(segLines 의 stack)와 다른 점: 막대를 칸 가득(틈 없이, 검은 테두리로만 가름) · 조각 숫자는 가로로만, 중간 굵기 ·
   합계는 적자까지 더한 값을 0 위 더미 위에(전부 적자인 칸은 아래에). 안 들어가는 숫자는 숨겨 두고 그 분기를 짚으면 보인다(.vh). */
// 점선 이름 — 부문 이익은 회사가 기준을 자주 바꿔 이름이 많고 길다(손값 306곳 가운데 40곳이 셋 이상). 겹치지 않게, 두 줄로 모자라면 줄을 더 둔다
// 매출 선 그림은 먼저 오른쪽·왼쪽·한 줄 위 순으로 자리를 찾고(markSpots), 하나라도 자리가 없으면(clash) 이쪽 배치로 바꾼다 —
// 알리바바처럼 한두 분기마다 기준이 바뀐 그림에서 이름끼리 겹쳐 아무것도 안 읽혔다(12/24)
function markSpots(marks, pts, { L, R, W, AX }) {
  const step = (W - L - R) / pts.length, A = (marks || []).map(([lab, nm]) => [L + step * pts.findIndex(r => r[0] === lab), nm]).filter(m => m[0] > L), box = [], spots = [];
  const two = (marks || []).length > 1;                       // 점선 이름이 둘 넘으면 두 줄 자리(T 64)
  let clash = false;
  A.forEach(([xn, nm]) => {
    if (!nm) return;
    const tw = [...nm].reduce((a, ch) => a + (ch.charCodeAt(0) > 0x2e80 ? AX : AX * 0.6), 0);
    const tries = (two ? [22, 40] : [22]).flatMap(dy => [[xn + 6, dy, 'start'], [xn - 6 - tw, dy, 'end']]);
    const t = tries.find(([a, dy]) => a >= 4 && a + tw <= W - R && !A.some(m => m[0] > a - 2 && m[0] < a + tw + 2) &&
      !box.some(b => b[1] === dy && a < b[0] + b[2] + 10 && b[0] < a + tw + 10));
    if (!t) { clash = true; return; }
    box.push([t[0], t[1], tw]);
    spots.push([t[2] === 'end' ? xn - 6 : xn + 6, t[1], t[2], nm]);
  });
  return { spots, clash };
}
function netMarks(marks, pts, g) {
  const { L, R, W, AX, K } = g, step = (W - L - R) / pts.length, P = 18 * K, end = W - R;
  const A = (marks || []).map(([lab, nm]) => ({ i: pts.findIndex(r => r[0] === lab), nm })).filter(m => m.i > 0 && m.nm).sort((p, q) => p.i - q.i);
  A.forEach(m => { m.x = L + step * m.i; m.f = AX; m.w = [...m.nm].reduce((a, ch) => a + (ch === ' ' ? 0.3 : ch.charCodeAt(0) > 0x2e80 ? 0.9 : 0.6), 0) * AX * K;
    if (m.w > end - 8) { m.f = AX * (end - 8) / m.w; m.w = end - 8; } });
  const free = (a, m, row) => a >= 4 && a + m.w <= end && !A.some(o => o.row === row && a < o.a + o.w + 10 && o.a < a + m.w + 10);
  // 점선 오른쪽 → 왼쪽, 다른 점선을 안 건너는 자리부터(두 줄까지). 없으면 건너도 되는 자리를 다섯 줄까지 — 단 같은 이름이 이미 적혀 있으면 점선만 둔다
  // (알리바바는 「사업부 기준 바뀜」 여섯이 네 줄로 쌓여 어느 점선 것인지 안 보였다)
  for (const over of [0, 1]) A.forEach(m => {
    if (m.row != null || (over && A.some(o => o.row != null && o.nm === m.nm))) return;
    const mid = Math.max(4, Math.min(m.x - m.w / 2, end - m.w));
    for (let row = 0; row < (over ? 5 : 2); row++) for (const [a, tx, an] of [[m.x + 6, m.x + 6, 'start'], [m.x - 6 - m.w, m.x - 6, 'end'], [mid, mid + m.w / 2, 'middle']].slice(0, 2 + over))
      if (m.row == null && free(a, m, row) && (over || !A.some(o => o !== m && o.x > a - 2 && o.x < a + m.w + 2))) Object.assign(m, { a, tx, an, row });
  });
  const on = A.filter(m => m.row != null), T = on.length ? 28 + P * (1 + Math.max(...on.map(m => m.row))) : 14;
  return { T, body: on.map(m => '<text x="' + m.tx.toFixed(1) + '" y="' + (T - 22 - P * m.row).toFixed(1) + '" text-anchor="' + m.an + '" style="font-size:' + m.f.toFixed(1) +
    'px;font-weight:700;fill:#cfd8e3;paint-order:stroke;stroke:#0b0f14;stroke-width:4px">' + esc(m.nm) + '</text>').join('') };
}
const netK = () => document.body.classList.contains('ph') ? PH_TXT : 1;     // 폰은 phFitWide 가 글씨를 1.5배로 키운다 — 그 크기로 잰다
const netEm = t => [...String(t)].reduce((a, ch) => a + (ch === ',' || ch === '.' ? 0.31 : ch === '-' ? 0.47 : ch === '%' ? 0.9 : 0.615), 0);   // 화면에서 잰 폭(상세창 숫자는 tabular-nums 라 1 도 0 과 같은 폭)
// 왼쪽 눈금이 그림 밖으로 잘리지 않게(12/25 — 100,000 이 00,000 으로 나갔다). axL: 긴 숫자면 왼쪽 자리를 넓힌다 · axF: 자리를 못 넓히는 그림은 그 눈금만 글씨를 줄인다
const axL = (base, ts) => Math.max(base, ...ts.map(t => Math.ceil(netEm(t) * 14 + 9)));
const axF = (t, L, fs) => Math.min(fs || 15, Math.floor((L - 9) / netEm(t) * 10) / 10);
const netN = v => { const a = Math.abs(v); return a >= 9.95 ? Math.round(v).toLocaleString() : a >= 0.095 ? v.toFixed(1) : a >= 0.005 ? v.toFixed(2) : '0'; };   // 0.6 · 9.4 · 10 · 103
// 칸마다 흑자 더미(up)·적자 더미(dn)·적을 합계(tot — 앞뒤 분기에는 있는 조각이 이 칸만 비어 합이 모자라면 null, 작은 조각(5% 미만)은 봐준다.
// 기준이 바뀐 점선 너머는 안 본다 — 알리바바 4Q25 는 새 이름 「이커머스 그룹」이 앞뒤에 있다고 멀쩡한 합계를 비웠다)
function netSums(names, pts, vis, opt, step, FS) {
  const on = names.map((_, j) => j).filter(vis), up = [], dn = [];
  pts.forEach((r, i) => { up.push(0); dn.push(0); on.forEach(j => { const v = opt.vals(i, j); if (v > 0) up[i] += v; else if (v < 0) dn[i] += v; }); });
  const cut = new Set((opt.marks || []).map(m => pts.findIndex(r => r[0] === m[0])));
  const near = (i, j, d) => { for (let k = 1; k <= 4 && !cut.has(d > 0 ? i + k : i - k + 1); k++) { const v = pts[i + d * k] && opt.vals(i + d * k, j); if (v != null) return Math.abs(v); } return null; };
  const tot = pts.map((r, i) => !on.some(j => opt.vals(i, j) != null) || on.some(j => { if (opt.vals(i, j) != null) return false;
    const a = near(i, j, -1), b = near(i, j, 1); return a != null && b != null && Math.max(a, b) > 0.05 * (up[i] - dn[i]); }) ? null : up[i] + dn[i]);
  // 합계 글씨 — 모든 칸 같은 크기. 옆 숫자와 안 닿는 크기로 하되 너무 잘아지면(적자 세 자리·네 자리) 12px 를 지키고 높이를 한 줄 엇갈린다(두 줄 안에 드는 크기까지).
  // 보잉 -0.05 · 인텔 0.04 처럼 0 언저리 합계 하나가 길어 모든 칸이 10px 이 됐다 — 조각이 1 을 넘는 그림의 합계는 소수 한 자리까지만
  const K = opt.K || 1, big = Math.max(0, ...up, ...dn.map(v => -v)) >= 1, tt = tot.map(v => v == null ? '' : big && Math.abs(v) < 0.95 ? (Math.abs(v) < 0.05 ? '0.0' : v.toFixed(1)) : opt.fmt(v)), em = tt.map(netEm);
  const pr = em.map((e, i) => i && tt[i] && tt[i - 1] ? (e + em[i - 1]) / 2 : 0).filter(v => v).sort((a, b) => b - a), sz = (room, e) => Math.floor(room / Math.max(0.6, e || 0) / K);
  const F = Math.max(K > 1 ? 8 : 10, Math.min(FS, sz(2 * step - 4, Math.max(...em)), Math.max(sz(step - 2, pr[Math.floor(pr.length / 5)]), K > 1 ? 13 : 12)));
  const zig = pts.some((r, i) => i && [i - 1, i].every(k => tt[k] && !up[k]) && (em[i - 1] + em[i]) / 2 * F * K + 2 > step);        // 전부 적자인 칸이 이어져 아래에서 엇갈리나
  return { on, up, dn, tot, tt, F, zig };
}
function netRange(S, K, px) {
  // 위아래로 합계 숫자 한 줄 자리를 둔다(아래는 전부 적자인 칸이 있을 때만). 자리는 그 더미가 아니라 **축 전체 폭**으로 잰다 — 니오 2Q19 -0.5 가 분기 이름에 걸렸다
  let hi = Math.max(0, ...S.up), lo = Math.min(0, ...S.dn);
  // 폰은 글씨가 커서 세 줄까지 엇갈린다 — 자리를 더 둔다
  const low = Math.min(0, ...S.dn.filter((v, i) => !S.up[i])), row = (K > 1 ? 28 : 22) * K, u = (hi - lo) / (px - 2 * row);
  if (hi) hi += row * u;
  if (low) lo = Math.min(lo, low - (S.zig ? S.F * K * (K > 1 ? 2.6 : 1.75) + 8 : row) * u);
  if (!(hi - lo > 0)) hi = 1;
  // 눈금 — 1·2·5 가운데 셋 넘게 찍히는 가장 성긴 것. 소수점은 눈금 간격만큼만(0.5 · 1.0)
  let k = 3 * Math.ceil(Math.log10(hi - lo)), stp, ticks;
  do { stp = [1, 2, 5][((k % 3) + 3) % 3] * Math.pow(10, Math.floor(k / 3)); ticks = [];
    for (let m = Math.ceil(lo / stp - 1e-9); m * stp <= hi + stp * 1e-9; m++) ticks.push(m * stp || 0); k--; } while (ticks.length < 3);
  const dec = Math.max(0, -Math.floor(Math.log10(stp) + 1e-9));
  return { lo, hi, ticks, fmt: v => v ? v.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) : '0' };
}
function netBars(names, pts, opt, S, g) {
  const { cx, y, step, n, FS } = g, K = opt.K || 1, bw = Math.min(step, 90), ends = [], pu = new Array(n).fill(0), pd = new Array(n).fill(0), solo = S.on.length === 1;
  const lastOf = j => pts.reduce((a, r, i) => opt.vals(i, j) != null ? i : a, -1), lastI = Math.max(...S.on.map(lastOf));
  const tt = S.tt, F = S.F, FK = F * K, box = [];                            // 조각 숫자는 합계보다 크게 안 쓴다 · box: 적은 숫자의 자리 [가운데, 밑줄, 폭, 높이]
  let body = '', hid = '';
  S.on.forEach(j => {
    const c = opt.colors[j], nm = names[j];
    let s = '<g class="sl" data-j="' + j + '">', h2 = s, lm = null;
    pts.forEach((r, i) => {
      const v = opt.vals(i, j);
      if (!v) return;
      const a = v > 0 ? pu[i] : pd[i], q = esc(r[0]), x = cx(i), txt = opt.fmt(v), t4 = bw < 40 && /^-?\d,\d{3}$/.test(txt), tin = t4 ? txt.replace(',', '') : txt;   // 네 자리는 조각 안에서만 쉼표를 뺀다 — 글씨가 덜 줄어든다
      if (v > 0) pu[i] += v; else pd[i] += v;
      const ya = y(Math.max(a, a + v)), h = Math.max(0.6, y(Math.min(a, a + v)) - ya), mid = ya + h / 2;
      s += '<rect data-q="' + q + '" x="' + (x - bw / 2).toFixed(1) + '" y="' + ya.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) +
        '" fill="' + c + '" style="stroke:#0b0f14;stroke-width:1"><title>' + esc(nm) + ' ' + q + ' ' + opt.tip(i, j) + '</title></rect>';
      lm = mid;
      if (solo && S.tot[i] != null) return;                                  // 한 줄만 켜면 위에 적는 합계가 곧 그 값이다
      const f = Math.min(FS - 2, F, Math.floor(Math.min((bw - (t4 ? 1 : 2)) / netEm(tin), (h - 2) / 0.78) / K * 10) / 10);
      if (f >= (K > 1 ? 7.5 : 8)) { box.push([x, mid + f * K * 0.36, netEm(tin) * f * K - 2, f * K]); s += '<text data-q="' + q + '" x="' + x.toFixed(1) + '" y="' + (mid + f * K * 0.36).toFixed(1) + '" text-anchor="middle" style="font-size:' + f +
        'px;font-weight:800;fill:#0b0f14;stroke:none;pointer-events:none">' + tin + '</text>'; }
      else {                                                                 // 분기를 짚으면 막대 오른쪽(끝 두 칸은 왼쪽)에, 한 줄을 강조하면 제 칸 안 조각 바로 바깥에(--x·--y, .vc)
        const L = i > n - 3 ? -1 : 1, fh = Math.max(10, Math.min(FS - 2, Math.floor((step - 2) / netEm(txt) / K))), hx = bw / 2 + 2;
        h2 += '<text class="vn vh vc" data-q="' + q + '" x="' + (x + hx * L).toFixed(1) + '" y="' + (mid + fh * K * 0.36).toFixed(1) + '"' + (L < 0 ? ' text-anchor="end"' : '') +
          ' style="font-size:' + fh + 'px;font-weight:800;paint-order:stroke;stroke:#0b0f14;stroke-width:4px;fill:' + c + ';--x:' + (-L * (hx + netEm(txt) * fh * K / 2)).toFixed(1) +
          'px;--y:' + ((v > 0 ? -1 : 1) * (h / 2 + fh * K * 0.5 + 1)).toFixed(1) + 'px">' + txt + '</text>'; }
    });
    body += s + '</g>'; hid += h2 + '</g>';
    if (opt.endLab && lm != null && lastOf(j) >= lastI - 2) ends.push({ y: lm, c, j, nm });       // 옛 기준에만 있던 이름은 끝 이름표를 안 단다(범례에 있다)
  });
  body += '<line x1="' + (cx(0) - step / 2).toFixed(1) + '" y1="' + y(0).toFixed(1) + '" x2="' + (cx(n - 1) + step / 2).toFixed(1) + '" y2="' + y(0).toFixed(1) + '" style="stroke:#c3ccd6;stroke-width:1.2;pointer-events:none"/>' + hid;
  // 합계 — 옆 합계·옆 막대 안 조각 숫자(도요타 1,106 이 옆 칸 160 을 덮었다)와 안 겹칠 때까지 그 바로 위로(적자뿐인 칸은 아래로) 비킨다.
  // 두 줄 넘게 밀려나면 남의 막대 숫자로 읽힌다(폰의 메이디 17,875 가 옆 막대 31,300 곁에 떴다) — 그 숫자만 줄여 제 막대 가까이 둔다
  pts.forEach((r, i) => {
    if (!tt[i]) return;
    const neg = !S.up[i] && S.dn[i] < 0;
    let b1 = null;
    for (let f = F; f >= Math.min(F, K > 1 ? 8 : 10) && !(b1 && b1.d <= FK * 1.52 + 5); f--) {
      const fk = f * K, w = netEm(tt[i]) * fk, x = Math.max(cx(0) - step / 2 - 3 + w / 2, Math.min(cx(n - 1) + step / 2 + 3 - w / 2, cx(i)));   // 양 끝 칸은 눈금·이름표에 안 걸리게 안으로 당긴다
      const y0 = neg ? y(S.dn[i]) + fk * 0.75 + 5 : y(S.up[i]) - 5;
      let yy = y0;
      for (let k = 0; k < 6; k++) {
        const on = box.filter(b => Math.abs(b[0] - x) < (b[2] + w) / 2 + 1.5 && yy - fk * 0.76 < b[1] + 1 && b[1] - b[3] * 0.76 < yy + 1);
        if (!on.length) break;
        yy = neg ? Math.max(...on.map(b => b[1])) + fk * 0.76 + 2 : Math.min(...on.map(b => b[1] - b[3] * 0.76)) - 2;
      }
      if (!b1 || Math.abs(yy - y0) < b1.d - 4) b1 = { f, fk, w, x, yy, d: Math.abs(yy - y0) };
    }
    const { f, fk, w, x, yy } = b1;
    box.push([x, yy, w, fk]);
    body += '<text class="vn" data-q="' + esc(r[0]) + '" x="' + x.toFixed(1) + '" y="' + yy.toFixed(1) + '" text-anchor="middle" style="font-size:' + f + 'px;font-weight:800;' + (w > step ? 'stroke-width:3px' : 'stroke:none') +       // 칸보다 넓은 숫자만 옆 막대에 묻히지 않게 어두운 테두리
      ';fill:' + (solo ? opt.colors[S.on[0]] : '#ffffff') + '">' + tt[i] + '</text>';
  });
  return { body, ends };
}
// 한 줄 강조(회원님 12/11) — 범례 이름이나 선·숫자에 마우스를 올리면 그 줄만 진하게
function segHl(e, on) {
  const t = e.target.closest && (e.target.closest('.seglg') || e.target.closest('.segwrap .sl'));
  const w = t && t.closest('.segwrap') || (t && document.querySelector('.segwrap[data-sid="' + t.dataset.sid + '"]'));
  if (!w) return;
  w.querySelectorAll('.sl.on').forEach(x => x.classList.remove('on'));
  if (!on) { w.classList.remove('hl'); return; }
  w.classList.add('hl');
  w.querySelectorAll('.sl[data-j="' + t.dataset.j + '"]').forEach(x => x.classList.add('on'));
}
document.addEventListener('click', e => {
  const t = e.target.closest && e.target.closest('[data-fin]');
  if (!t || !MD_FIN) return;
  const k = t.dataset.fin;
  FIN_OFF.has(k) ? FIN_OFF.delete(k) : FIN_OFF.add(k);
  if (['rev', 'gpm', 'opm'].every(x => FIN_OFF.has(x))) FIN_OFF.delete(k);   // 다 끄면 빈 그림 — 마지막 하나는 안 꺼진다
  finRgSet(FINRG);
});
document.addEventListener('mouseover', e => segHl(e, true));
document.addEventListener('mouseout', e => segHl(e, false));
document.addEventListener('click', e => {
  const t = e.target.closest && e.target.closest('.seglg');
  if (!t) return;
  const R = SEGR[t.dataset.sid]; if (!R) return;
  const j = +t.dataset.j, O = t.dataset.k === 'y' ? (R.offY || (R.offY = new Set())) : R.off;   // 성장률 범례는 성장률 그림만
  O.has(j) ? O.delete(j) : O.add(j);
  const P = t.dataset.k === 'y' && R.sg.mr || R.pts;    // 이익률 그림은 이익률이 있는 줄만 센다(12/24)
  const vis = R.names.filter((_, k) => P.some(r => r[k + 1] != null) && !O.has(k));
  if (!vis.length) O.delete(j);                        // 다 끄면 빈 그림이 된다 — 마지막 하나는 안 꺼진다
  const w = document.querySelector('.segwrap[data-sid="' + t.dataset.sid + '"]');
  if (w) w.innerHTML = segRender(t.dataset.sid);
});

/* 숫자에서 단위를 뗀다. 막대마다 '억'·'B' 를 붙이면 자릿수가 눈에 안 들어온다.
   대신 눈금 하나를 골라 제목에 '(단위: bil JPY)' 로 한 번만 적는다.
   눈금은 제일 큰 값이 세 자리 이상 되는 것 중 가장 큰 것으로 고른다 —
   도요타는 bil JPY(13,525), 산리오는 mil JPY(55,500) 가 된다. */
/* **k(천) 단위는 어떤 경우에도 쓰지 않는다 — 제일 작은 눈금은 mil**(회원님 12/17 트위스트 바이오: "어떤 경우에도 k usd 로는 하지마라 mil USD로 해라").
   작은 회사는 21.6 · 9.2 처럼 작은 수가 되지만 fmtN 이 두 자리부터 소수점을 뗀다. 주당 값(USD/주)은 unitFor 를 안 탄다. */
const BIL_USD = 1e10;   // 분기 매출 최고가 100억 달러 넘는 거대 회사만 bil USD — 0.52·1.5 는 견주기 불편하다(회원님 12/28)
const SCALES = [[1e12, 'tril'], [1e9, 'bil'], [1e6, 'mil']];
function unitFor(max, cur) {
  if (cur === 'KRW') return { div: 1e8, ko: '억 원' };   // 회원님 12/9: 한국 실적은 억 원으로(국내 관행)
  const hit = SCALES.find(([n]) => max / n >= 100) || SCALES[SCALES.length - 1];
  return { div: hit[0], ko: (hit[1] ? hit[1] + ' ' : '') + (cur || 'USD') };
}
const fmtN = v => {
  const a = Math.abs(v);
  return a === 0   ? '0'
       : a >= 10   ? Math.round(v).toLocaleString()
       : a >= 1    ? v.toFixed(1)          // 회원님 규칙(12/9로 바뀜): 3.2 · 13 · 103 — 두 자리부터 소수점 없이
                   : v.toFixed(2);
};
/* 축 눈금은 딱 떨어지는 수로. 55,518 같은 값이 축에 적혀 있으면 읽는 데 방해만 된다. */
function niceMax(v) {
  const p = Math.pow(10, Math.floor(Math.log10(v || 1)));
  for (const m of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8]) if (p * m >= v) return p * m;
  return p * 10;
}
const pcN = v => { const r = Math.round(v * 100); return (r === 0 ? 0 : r) + '%'; };   // '-0%' 를 안 쓴다
/* 성장률 축 — 회원님(11/01): 코로나 전후(20~22년) -50%·+180% 같은 값 때문에 최근이 납작해진다,
   역성장은 -20% 밑으로는 안 봐도 된다. 그래서 아래는 -20% 에서 자르고, 위는 **최근 12기간**의 최댓값으로 잡는다.
   넘치는 점은 축 끝에 붙이되 숫자는 실제 값을 적는다(눌러 담되 속이지 않는다). */
// 넘치는 값을 **잘라 붙이지 않고 위·아래 띠에 눌러 담는다**(회원님 11/01: "큰 숫자끼리 높낮이가 없이 일자라
// 무슨 숫자였는지 모르겠다 — 어디가 제일 높았는지는 보여야"). 가운데(-20%~최근 최댓값)는 그대로, 그 위 넘친 값은
// 맨 위 20% 띠에, -20% 밑은 맨 아래 15% 띠에 차례대로 앉힌다. 경계에는 점선을 긋는다.
function yoyMap(vals, recent) {
  const [lo, hi] = yoyRange(vals, recent);
  const vmax = Math.max(hi, ...vals), vmin = Math.min(lo, ...vals);
  // 끝값이 눈금과 1%p 도 안 떨어지면 띠를 안 만든다 — 눈금에 -20% 가 두 번 찍혔다(론자 사업부 -20.4%, 12/22)
  const top = vmax > hi + 0.01 ? 0.2 : 0, bot = vmin < lo - 0.01 ? 0.15 : 0, core = 1 - top - bot;
  const pos = v => v > hi && !top ? 1 : v < lo && !bot ? 0 : v > hi ? bot + core + top * (v - hi) / (vmax - hi)
                 : v < lo ? bot * (v - vmin) / (lo - vmin)
                 : bot + core * (v - lo) / (hi - lo);
  const ticks = [lo, 0, hi].filter((v, k) => k === 1 || v !== 0);
  if (top) ticks.push(vmax);
  if (bot) ticks.unshift(vmin);
  return { lo, hi, pos, ticks, breaks: [top ? hi : null, bot ? lo : null].filter(v => v != null) };
}
/* 마진 축(mgChart · 회원님 12/17 로블록스) — 성장률 축(yoyMap)처럼 위를 눌러 담으면 4Q20 31% 가 30% 보다 한참 위로 그려져 속인다.
   그래서 0 을 끼고 고르게 — 눈금은 10%·20%·50% 중 7칸 안에 드는 것. 적자 회사의 -60% 밑만 아래 띠에 눌러 담는다(숫자는 실제 값). */
function mgMap(vals, cut) {                                  // cut: 어디부터 눌러 담나 — 이익 그림은 -80% 까지는 그대로(구글 클라우드 -62% 가 뚝 떨어져 보였다), 셋에 하나 넘게 -60% 밑이면 아예 안 누른다(다 바닥에 붙었다)
  const vmin = Math.min(0, ...vals), mx = Math.max(0.05, ...vals), mn = Math.max(cut, vmin);
  let stp = 0.05, lo = 0, hi = 0;
  for (stp of [0.05, 0.1, 0.2, 0.5, 1]) { lo = Math.floor(mn / stp + 1e-9) * stp; hi = Math.ceil(mx / stp - 1e-9) * stp; if ((hi - lo) / stp <= 7) break; }
  const bot = vmin < lo - 1e-9 ? 0.15 : 0, core = 1 - bot;
  const pos = v => v < lo ? bot * (v - vmin) / (lo - vmin) : bot + core * (Math.min(v, hi) - lo) / (hi - lo);
  const ticks = [];
  for (let v = lo; v <= hi + 1e-9; v += stp) ticks.push(Math.round(v * 1000) / 1000);
  if (bot) ticks.unshift(vmin);
  return { lo, hi, pos, ticks, breaks: bot ? [lo] : [] };
}
function yoyRange(vals, recent) {
  const r = (recent && recent.length ? recent : vals);
  let lo = Math.max(-0.2, Math.min(0, ...vals)), hi = Math.max(0.05, ...r.filter(v => v > -0.2));
  const stp = (hi - lo) > 0.8 ? 0.2 : (hi - lo) > 0.3 ? 0.1 : 0.05;
  lo = lo < 0 ? Math.max(-0.2, Math.floor(lo / stp) * stp) : 0;
  hi = Math.ceil(hi / stp + 0.25) * stp;
  return [lo, hi];
}


/* 상세창 기간 — 고른 기간은 모든 회사에 같이 쓴다(새로고침하면 전체로). */
var FINRG_UI = null, MD_FIN = null, FINRG = ES_KEEP.finrg || { full: 1 };
// 분기 실적 그림에서 끈 것(매출·GPM·OPM — 범례나 선 끝 이름을 누르면 끄고 켠다, 회원님 12/21). 다른 회사를 열면 다 켠다.
var FIN_OFF = new Set();
/* 보기 단추 둘(회원님 12/12) — ① mil USD: 실적·사업부·지역·수주를 **그 분기 평균 환율**(D.fx — 실적 비교 칸과 같은 것)로 달러로 바꿔
   YoY 도 달러 기준이 된다. 사이트 원칙(통화 환산 안 함)은 기본값으로 지키고, 단추를 눌렀을 때만. 환율이 없는 분기는 빈칸(지어 넣지 않는다).
   ② 누적 막대: 사업부·지역 매출 그림(위 그림만)을 선 대신 쌓은 막대로. 둘 다 새로고침하면 꺼진다(12/22). */
var FINUSD = !!ES_KEEP.finusd, SEGSTK = !!ES_KEEP.segstk;
function usdRate(cur, lab) {
  if (!cur || cur === 'USD') return 1;
  const i = cmpQi(String(lab).replace(/E$/, ''));
  if (i == null) return null;
  if (/H/.test(lab)) { const a = cmpFx(cur, i), b = cmpFx(cur, i - 1); return a && b ? (a + b) / 2 : null; }
  return cmpFx(cur, i);
}
const usdPts = (pts, cur) => (pts || []).map(p => {
  const r = usdRate(cur, p[0]);
  return [p[0]].concat(p.slice(1).map(v => v == null ? null : r ? v / r : null));
});
const usdOk = cur => !cur || cur === 'USD' || !!(D.fx || {})[cur];
// 현지 통화 전년비를 달러 기준으로 — 두 기간 환율만큼만 옮긴다(12/22)
const usdYo = (yo, cur) => { const o = {};
  Object.keys(yo).forEach(l => { const a = usdRate(cur, l), b = usdRate(cur, l.slice(0, 2) + String(+l.slice(2) - 1).padStart(2, '0'));
    o[l] = yo[l] == null || !a || !b ? null : (1 + yo[l]) * b / a - 1; });
  return o; };
function usdFin(f) {
  if (!FINUSD || !f || !usdOk(f.cur)) return f;
  const cur = f.cur || 'USD', o = Object.assign({}, f, { cur: 'USD', usd: 1, points: usdPts(f.points, cur) });
  if (f.nq) { const r = usdRate(cur, f.nq[0]); o.nq = r ? f.nq.map((v, k) => (k === 1 || k === 3) && v != null ? v / r : v) : null; }
  if (f.yoyo) o.yoyo = usdYo(f.yoyo, cur);
  if (f.half) o.half = Object.assign({}, f.half, { cur: 'USD', usd: 1, points: usdPts(f.half.points, f.half.cur || cur) });
  return o;
}
// 연간 지역(D.geoy) — 그 결산 연도 네 분기 평균 환율. sg.fy = 결산월
const usdYear = sg => { if (!FINUSD || !usdOk(sg.cur)) return sg;
  const q = Math.floor((sg.fy + 2) / 3) - 1;
  return Object.assign({}, sg, { usd: 1, pts: sg.pts.map(p => {
    const i = (2000 + +p[0].slice(2)) * 4 + q, r = sg.cur === 'USD' ? [1] : [0, 1, 2, 3].map(k => cmpFx(sg.cur, i - k)), a = r.every(x => x) ? r.reduce((x, y) => x + y, 0) / r.length : null;
    return [p[0]].concat(p.slice(1).map(v => v == null || !a ? null : v / a)); }) }); };
const usdSeg = (sg, cur) => { if (!sg || !FINUSD || !usdOk(cur)) return sg;
  const o = Object.assign({}, sg, { usd: 1, pts: usdPts(sg.pts, cur) });
  if (sg.yoyo) { o.yoyo = {}; Object.keys(sg.yoyo).forEach(nm => { o.yoyo[nm] = usdYo(sg.yoyo[nm], cur); }); }
  return o; };
function finTools(cur) {
  if (!usdOk(cur)) return '';
  return '<div class="fintools">' +
    (usdOk(cur) ? '<button type="button" class="cmpb' + (FINUSD ? ' on' : '') + '" data-ft="usd" title="그 분기 평균 환율로 달러 환산 — YoY 도 달러 기준">mil USD' + (FINUSD ? ' ✓' : '') + '</button>' : '') +
    '</div>';
}
document.addEventListener('click', e => {
  const t = e.target.closest && e.target.closest('.fintools [data-ft]');
  if (!t) return;
  const all = () => [...document.querySelectorAll('.fintools [data-ft]')], k = all().indexOf(t), y0 = t.getBoundingClientRect().top;
  if (t.dataset.ft === 'usd') FINUSD = !FINUSD; else SEGSTK = !SEGSTK;
  finRgSet(FINRG);
  // 다시 그린 뒤에도 누른 단추가 그 자리에 있게(폰에서 위 그림 높이가 달라져 800px 밀렸다, 1/2)
  const fix = () => { const b = all()[k]; if (!b) return;
    for (let p = b.parentElement; p; p = p.parentElement) { const d = b.getBoundingClientRect().top - y0; if (Math.abs(d) < 1) break; if (p.scrollHeight > p.clientHeight) p.scrollTop += d; } };
  fix(); requestAnimationFrame(fix); setTimeout(fix, 120);
});
/* 차트 밑 분기 글씨 줄을 끌어서 기간 고르기(회원님 12/12: "밑에 1Q18 글씨를 건드려서 기간 조정 — 그 글씨는 그대로").
   글씨 위에 안 보이는 칸(axhit)만 얹는다 — 모양은 하나도 안 바뀐다. 끌면 옅은 띠로 고른 칸을 보여 주고, 놓으면
   그 기간이 된다. 두 번 누르면 전체 기간. 상세창(#mdFin)은 FINRG, 실적 비교(#cmpOut, 12/22)는 CS.from·to 를 바꾼다(cmpAx).
   차트 프로그램처럼(회원님 12/12): **왼→오로 긁으면 확대, 오→왼으로 긁으면 한 단계 전으로**(확대 이력 AX_HIST, 없으면 전체). */
/* 분기 짚기(회원님 12/15): 그림 위에 마우스를 올리면(폰은 누르면) 그 분기 칸에 옅은 띠, 점을 키우고 막대를 노랗게,
   규칙대로 숨겨 둔 숫자(.vh)도 그 분기 것은 보인다. 같은 묶음(사업부 그림 = .segwrap, 실적 그림 = .finwrap)의
   다른 그림(금액↔YoY)도 같은 분기를 같이 짚는다. 칸 자리는 svg 의 data-ql·data-qs·data-qlabs 로 안다. */
function qAttr(labs, L, step) {
  if (/^FY/.test(labs[0] || '')) return '';      // 연간 그림(D.geoy)은 분기 짚기·기간 끌기에 안 낀다
  return ' data-ql="' + L + '" data-qs="' + step.toFixed(3) + '" data-qlabs="' + labs.map(esc).join(',') + '"';
}
function qBand(base) { return '<rect class="qband" x="0" y="0" width="0" height="' + base + '"/>'; }
(function qHoverInit() {
  let grp = null, cur = null;
  const clear = () => {
    if (!grp) return;
    grp.querySelectorAll('.qon').forEach(x => x.classList.remove('qon'));
    grp.querySelectorAll('g.qtop').forEach(x => x.remove());
    grp.querySelectorAll('.qhide').forEach(x => x.classList.remove('qhide'));
    grp.querySelectorAll('rect.qband').forEach(b => { b.classList.remove('mv'); b.setAttribute('width', 0); });
    grp = cur = null;
  };
  const at = e => {
    const svg = e.target.closest && e.target.closest('svg.finsvg[data-qlabs]');
    if (!svg) return null;
    const m = svg.getScreenCTM(); if (!m) return null;
    const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const x = pt.matrixTransform(m.inverse()).x, labs = svg.dataset.qlabs.split(',');
    const i = Math.floor((x - +svg.dataset.ql) / +svg.dataset.qs);
    if (i < 0 || i >= labs.length) return null;
    return { svg, q: labs[i] };
  };
  const show = e => {
    const h = at(e);
    if (!h) { if (e.type !== 'pointermove' || e.pointerType === 'mouse') clear(); return; }
    const g = h.svg.closest('.segwrap') || h.svg.closest('.finwrap') || h.svg.parentNode;
    if (g === grp && h.q === cur) return;
    const mv = g === grp;                                   // 같은 그림 안에서 옮길 때만 띠가 미끄러진다(motion.js)
    clear(); grp = g; cur = h.q;
    g.querySelectorAll('svg.finsvg[data-qlabs]').forEach(svg => {
      const labs = svg.dataset.qlabs.split(','), i = labs.indexOf(cur), b = svg.querySelector('rect.qband');
      if (i < 0 || !b) return;
      const st = +svg.dataset.qs;
      b.setAttribute('x', (+svg.dataset.ql + st * i).toFixed(1)); b.setAttribute('width', st.toFixed(1));
      b.classList.toggle('mv', mv);
    });
    g.querySelectorAll('[data-q="' + CSS.escape(cur) + '"]').forEach(x => x.classList.add('qon'));
    if (g.classList.contains('segwrap')) g.querySelectorAll('svg.finsvg[data-qlabs]').forEach(lay);
  };
  // 짚은 분기의 숫자는 맨 위 겹으로 옮겨 다시 줄 세운다(회원님 12/15 "올리면 숫자 뜬다며 어닌데?") — 커진 점·다른 줄에 가리지 않고,
  // 숫자끼리도 한 줄 높이씩 떨어지게. 원래 숫자는 그동안 숨기고, 마우스가 떠나면 되돌린다.
  const lay = svg => {
    const ts = [...svg.querySelectorAll('text.vn.qon[data-q]')]
      .filter(t => t.hasAttribute('y') && !t.hasAttribute('transform') && getComputedStyle(t).display !== 'none');
    if (!ts.length) return;
    const fs = parseFloat(ts[0].style.fontSize) || 16, gap = fs + 1, band = svg.querySelector('rect.qband');
    const bot = band ? +band.getAttribute('height') - 2 : 1e9;
    const it = ts.map(t => ({ t, y: +t.getAttribute('y') })).sort((a, b) => a.y - b.y);
    for (let k = 1; k < it.length; k++) it[k].y = Math.max(it[k].y, it[k - 1].y + gap);
    const over = it[it.length - 1].y - bot;
    if (over > 0) { it[it.length - 1].y -= over; for (let k = it.length - 2; k >= 0; k--) it[k].y = Math.min(it[k].y, it[k + 1].y - gap); }
    const top = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    top.setAttribute('class', 'qtop');
    it.forEach(o => {
      const c = o.t.cloneNode(true);
      c.setAttribute('y', o.y.toFixed(1)); c.classList.remove('vh'); c.removeAttribute('data-q');
      top.appendChild(c); o.t.classList.add('qhide');
    });
    svg.appendChild(top);
  };
  document.addEventListener('pointermove', show);
  document.addEventListener('pointerdown', show);
})();
var AX_HIST = [];
function axHit(labs, L, step, y0, h) {
  return '<rect class="axhit" role="slider" aria-label="기간" x="' + L + '" y="' + y0 + '" width="' + (step * labs.length).toFixed(1) + '" height="' + h +
    '" data-labs="' + labs.map(esc).join(',') + '" style="fill:transparent;cursor:ew-resize;touch-action:pan-y"/>';
}
(function axHitInit() {
  let d = null;
  const idx = (ev, r) => { const b = r.getBoundingClientRect(), n = d ? d.labs.length : 1;
    return Math.max(0, Math.min(n - 1, Math.floor((ev.clientX - b.left) / b.width * n))); };
  const ok = l => l && !/E$/.test(l) && cmpQi(l) != null;
  document.addEventListener('pointerdown', e => {
    const r = e.target.closest && e.target.closest('#mdFin rect.axhit, #cmpOut rect.axhit'); if (!r) return;
    const labs = r.dataset.labs.split(',');
    d = { r, labs, cmp: !!r.closest('#cmpOut'), i0: 0, i1: 0, x: +r.getAttribute('x'), w: +r.getAttribute('width') };
    d.i0 = d.i1 = idx(e, r);
    const svg = r.ownerSVGElement, hl = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    hl.setAttribute('y', 0); hl.setAttribute('height', +r.getAttribute('y') + +r.getAttribute('height'));
    hl.setAttribute('style', 'fill:rgba(255,255,255,.08);pointer-events:none');
    svg.insertBefore(hl, r); d.hl = hl;
    try { r.setPointerCapture(e.pointerId); } catch (_) {}
    paint();
  });
  const paint = () => { const st = d.w / d.labs.length, a = Math.min(d.i0, d.i1), b = Math.max(d.i0, d.i1);
    d.hl.style.fill = d.i1 < d.i0 ? 'rgba(255,120,120,.10)' : 'rgba(255,255,255,.08)';   // 오→왼(되돌리기)은 붉은 띠
    d.hl.setAttribute('x', (d.x + st * a).toFixed(1)); d.hl.setAttribute('width', (st * (b - a + 1)).toFixed(1)); };
  document.addEventListener('pointermove', e => { if (!d) return; d.i1 = idx(e, d.r); paint(); });
  document.addEventListener('pointerup', () => {
    if (!d) return;
    const { labs, i0, i1, hl, cmp } = d; d = null; hl.remove();
    if (i1 < i0 && cmp) { cmpAx('back'); return; }
    if (i1 < i0) { finRgSet(AX_HIST.pop() || { full: 1 }); return; }     // 오→왼 = 전 단계로
    let a = Math.min(i0, i1), b = Math.max(i0, i1);
    while (a <= b && !ok(labs[a])) a++;
    while (b >= a && !ok(labs[b])) b--;
    if (b - a < 1) return;                      // 한 칸만 누른 것은 고르기가 아니다
    if (cmp) { cmpAx({ a: labs[a], b: labs[b] }); return; }
    AX_HIST.push(FINRG); if (AX_HIST.length > 20) AX_HIST.shift();
    finRgSet({ a: labs[a], b: labs[b] });
  });
  document.addEventListener('pointercancel', () => { if (d) { d.hl.remove(); d = null; } });   // 폰에서 위아래로 밀면 고르기를 그만둔다
  document.addEventListener('dblclick', e => {
    if (e.target.closest && e.target.closest('#cmpOut rect.axhit')) { cmpAx('full'); return; }
    if (e.target.closest && e.target.closest('#mdFin rect.axhit')) { AX_HIST = []; finRgSet({ full: 1 }); }
  });
})();
function finRgSet(o) {
  FINRG = o;
  if (!MD_FIN) return;
  const el = document.getElementById('mdFin'), keep = [];
  for (let p = el; p; p = p.parentElement) if (p.scrollTop) keep.push([p, p.scrollTop]);
  mdPut(MD_FIN.join(':'), mdGen(MD_FIN[0], MD_FIN[1]), 'all');
  keep.forEach(([p, t]) => { p.scrollTop = t; });
}
/* 실적 차트의 GPM(회원님 12/21) — 빌드가 같은 소스의 GP÷매출로 셈해 f.gpm = [첫 분기 이름, 글자열] 로 싣는다
   (분기 하나에 글자 하나: chr(0x400 + 0.5%p 단위), 빈 분기 '.'). 분기 이름은 화면 실적 차트와 같은 것이라 칸이 어긋나지 않는다. */
let GPM_AT = null;
function finGpm(key, f0) {
  const g = f0 && f0.gpm;
  if (!g || (f0.freq !== 'Q' && f0.freq !== 'H')) return null;
  const q0 = cmpQi(g[0]), st = f0.freq === 'H' ? 2 : 1;   // 반기 회사(론자·우시바이오)는 반기 하나에 글자 하나(12/22)
  if (q0 == null) return null;
  const out = {};
  let n = 0;
  (f0.points || []).forEach(p => {
    const q = cmpQi(p[0]), ch = q == null ? '.' : g[1].charAt((q - q0) / st);
    if (!ch || ch === '.') return;
    out[p[0]] = (ch.charCodeAt(0) - 0x400) / 200; n++;
  });
  return n >= 2 ? out : null;
}
function finChart(f, rg) {
  /* 그림 둘.
       (1) 매출 막대(왼쪽 축) + 영업이익률 선(오른쪽 축)  — 한 그래프에 겹쳐 그린다
       (2) 매출 성장률(YoY)

     영업이익률 축은 **그 종목의 값 언저리로 좁게** 잡는다. 0~100% 로 넓게 잡으면
     15%~27% 짜리 등락이 한 줄로 눌려 보이질 않는다. 회원님이 보내준 그림도
     오른쪽 축이 0~18% 로 좁게 잡혀 있어서 마진 흐름이 읽힌다. */
  const all = f.points;
  const back = f.freq === 'H' ? 2 : 4;
  // 성장률은 자르기 전에 계산한다 — 자른 뒤 계산하면 앞 네 분기가 빈다.
  const yoyAll = all.map((p, i) => {
    if (f.yoyo && p[0] in f.yoyo) return f.yoyo[p[0]];      // 기준이 바뀐 해 — 같은 기준끼리 견준 값(론자 12/22)
    const prev = all[i - back];
    return (prev && prev[1] > 0) ? p[1] / prev[1] - 1 : null;      // 앞 해 매출이 음수(투자 평가손)면 성장률이 뜻이 없다
  });
  const N = 36;                       // 1Q18 부터 다 보이게(회원님 10/30) — 칸은 46px 그대로, 그림이 넓어진다
  // 1Q18 앞은 그리지 않는다(회원님 10/30: "1Q18 부터 하라니까"). 2017 분기는 1Q18 전년비 계산에만 쓴다.
  let keep = all.map((p, i) => i).filter(i => labFrom18(all[i][0])).slice(-N);
  if (rg) keep = keep.filter(i => { const q = cmpQi(all[i][0]); return q != null && q >= rg[0] && q <= rg[1]; });   // 기간 막대(12/10)
  const pts = keep.map(i => all[i]), yoy = keep.map(i => yoyAll[i]);
  if (!pts.length) return '';                  // 1Q18 뒤 숫자가 없는 회사(옛 분기만 남은 일본 9636·1997) — 상세창이 통째로 멈췄다(12/22)
  const latest = pts.length ? pts[pts.length - 1][0] : '';
  // 다음 분기 가이던스 E칸(회원님 12/11) — 맨 오른쪽에 노란 띠 + 점선 막대. 최신 실적 바로 다음 분기일 때만
  // (실시간 서버가 새 분기를 얹었으면 그 전망은 지난 것이라 뺀다). 기간 막대로 끝을 잘랐을 때도 뺀다.
  const NQ = f.freq === 'Q' && f.nq;
  let iE = -1;
  if (NQ && keep.length && keep[keep.length - 1] === all.length - 1 && cmpQi(NQ[0]) != null &&
      cmpQi(NQ[0]) === cmpQi(all[all.length - 1][0]) + 1) {
    const ly = NQ[0][0] + 'Q' + String((+NQ[0].slice(2) + 99) % 100).padStart(2, '0');
    const py = all.find(p => p[0] === ly);
    pts.push([NQ[0] + 'E', NQ[1], NQ[3] != null ? NQ[3] : null]);   // [3] = 영업이익 전망(있을 때만)
    yoy.push(py && py[1] ? NQ[1] / py[1] - 1 : null);
    iE = pts.length - 1;
  }

  const rmaxRaw = Math.max(...pts.map(p => p[1]), 1);
  // 막대 숫자는 두~네 자리로 — 5자리(25,908 mil JPY)면 칸이 좁아 겹친다. 10 이상이 되는 가장 큰 단위(25.9 bil JPY).
  const hitU = SCALES.find(([d]) => rmaxRaw / d >= 10) || SCALES[SCALES.length - 1];
  // 분기 매출 100억 달러↑(BIL_USD)는 bil USD — 어도비 6,760 처럼 4자리 mil 숫자가 옆 막대와 붙었다(회원님 12/21 「큰 회사만 bil」)
  const U = (f.usd || (f.cur || 'USD') === 'USD') ? (rmaxRaw >= BIL_USD ? { div: 1e9, ko: 'bil USD' } : { div: 1e6, ko: 'mil USD' }) : f.cur === 'KRW' ? (rmaxRaw >= 1e12 ? { div: 1e12, ko: '조 원' } : { div: 1e8, ko: '억 원' })  // 한국은 억 원(회원님 12/9) — 분기 1조 넘는 회사는 조 원(7자리 숫자가 겹쳐서)
    : { div: hitU[0], ko: (hitU[1] ? hitU[1] + ' ' : '') + (f.cur || 'USD') };
  const sc = v => v / U.div;

  const n = pts.length, nowI = iE >= 0 ? iE - 1 : n - 1;
  // E칸 뒤의 옅은 노란 띠(위 끝 T 에서 분기 이름 줄까지)
  const band = (H, T) => iE < 0 ? '' : '<rect x="' + (cx(iE) - step / 2).toFixed(1) + '" y="' + (T - 30) + '" width="' + step.toFixed(1) +
    '" height="' + (H - T + 30) + '" style="fill:rgba(255,203,5,.10)"/>';
  // 칸을 촘촘히(30px) 두고 글씨를 키운다 — 36칸을 46px 로 넓게 그려 화면에 줄여 넣으니 글씨가 깨알 같았다(회원님 10/31).
  const W = Math.max(820, n * 28), L = 62, R = 56;   // 회원님 12/9: 숫자 키우고 그래프는 살짝 좁게
  const step = (W - L - R) / n;
  const rot = step < 40;                       // 칸이 좁으면 분기 이름을 세워 쓴다(엑셀처럼)
  const B = rot ? 58 : 44;
  const cx = i => L + step * i + step / 2;
  // 분기 이름 줄에만 해마다 옅은 칸막이(4Q|1Q 사이) — 1234 / 1234 계절성이 눈에 들어오게(회원님 10/31)
  const xlab = (H) => pts.map((p, i) => {
    const y0 = H - B;
    const sep = (i > 0 && /^1[QH]/.test(p[0])) ? '<line x1="' + (cx(i) - step / 2).toFixed(1) + '" y1="' + (y0 + 3) +
      '" x2="' + (cx(i) - step / 2).toFixed(1) + '" y2="' + (H - 2) + '" style="stroke:rgba(255,255,255,.22);stroke-width:1"/>' : '';
    const t = rot
      ? '<text class="fx' + (i === nowI ? ' now' : '') + '" transform="translate(' + (cx(i) + 4).toFixed(1) + ',' + (y0 + 8) +
        ') rotate(-90)" text-anchor="end" style="font-size:15px' + (i === iE ? ';fill:#FFCB05;font-weight:800' : '') + '">' + p[0] + '</text>'
      : '<text class="fx' + (i === nowI ? ' now' : '') + '" x="' + cx(i).toFixed(1) + '" y="' + (y0 + 20) +
        '" text-anchor="middle" style="font-size:15px' + (i === iE ? ';fill:#FFCB05;font-weight:800' : '') + '">' + p[0] + '</text>';
    return sep + t;
  }).join('');
  // 숫자가 칸보다 넓으면 한 칸 걸러 한 줄 위로 — 옆 숫자와 붙지 않게
  const wide = txt => String(txt).length * 16 * 0.6 > step * 0.96;

  // 회사가 기준을 바꾼 자리(f.marks: [[기간, 사건 이름]]) — 사업부 그림(segLines 의 marks)과 같은 점선 + 이름(론자 12/22)
  const mkSvg = (H, T, nm) => (f.marks || []).map(([lab, t]) => {
    const i = pts.findIndex(p => p[0] === lab);
    if (i <= 0) return '';
    const xn = cx(i) - step / 2, tw = [...t].reduce((a, ch) => a + (ch.charCodeAt(0) > 0x2e80 ? 15 : 9), 0), left = xn + 6 + tw > W - R;
    return '<line x1="' + xn.toFixed(1) + '" y1="' + (T - 18) + '" x2="' + xn.toFixed(1) + '" y2="' + (H - B) +
      '" style="stroke:rgba(255,255,255,.55);stroke-width:1.5;stroke-dasharray:5 4;pointer-events:none"/>' + (!nm ? '' :
      '<text x="' + (left ? xn - 6 : xn + 6).toFixed(1) + '" y="' + (T - 22) + '" text-anchor="' + (left ? 'end' : 'start') +
      '" style="font-size:15px;font-weight:700;fill:#cfd8e3;paint-order:stroke;stroke:#0b0f14;stroke-width:4px">' + esc(t) + '</text>');
  }).join('');

  /* ── (1) 분기 실적: 매출 막대 + GPM·OPM 선 ─────────────────── */
  const H1 = 420, T1 = 46, BASE1 = H1 - B;
  const rmax = niceMax(sc(rmaxRaw));
  const OF = f.opmFix || {};      // 영업이익 숫자는 없고 이익률만 원문에서 아는 분기(앱러빈 옛 분기 — 앱 포함 전사 기준)
  const opm0 = pts.map((p, i) => (p[2] != null && p[1] > 0) ? [i, p[2] / p[1]] : (OF[p[0]] != null ? [i, OF[p[0]]] : null)).filter(Boolean);
  const opm = FIN_OFF.has('opm') ? [] : opm0, revOn = !FIN_OFF.has('rev');   // 끈 것은 축 계산에서도 뺀다
  // GPM(회원님 12/21) — 가이던스 E칸은 빼고. 회색 선.
  const GP0 = GPM_AT ? pts.map((p, i) => i !== iE && GPM_AT[p[0]] != null ? [i, GPM_AT[p[0]]] : null).filter(Boolean) : [];
  const GP = FIN_OFF.has('gpm') ? [] : GP0;
  const gv = GP.map(o => o[1]), ov = opm.map(o => o[1]);
  // GPM 최저가 OPM 최고보다 한참 위면(두 선 폭 합의 절반보다, 5%p 보다 더) 가운데 % 를 잘라
  // GPM 은 위 띠, OPM 은 아래 띠에 각자 축으로 그린다(회원님 12/21 로블록스·코스트코). 막대는 키 62% 까지만 — GPM 숫자와 안 부딪히게.
  const spn = a => Math.max(...a) - Math.min(...a);
  const BRK = GP.length >= 2 && ov.length >= 2 && (Math.min(...gv) - Math.max(...ov)) > Math.max(0.05, 0.5 * (spn(gv) + spn(ov)));
  const BARH = BRK ? 0.62 : 1;
  const ry = v => BASE1 - (BASE1 - T1) * BARH * v / rmax;
  const mBand = (vals, b0, b1) => {
    const mn = Math.max(-1, Math.min(...vals)), mx = Math.min(1, Math.max(...vals)), sp = (mx - mn) || 0.02, lo = mn - sp * 0.15, hi = mx + sp * 0.15;
    const fn = v => BASE1 - (BASE1 - T1) * (b0 + (b1 - b0) * (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo));
    fn.mn = mn; fn.mx = mx; fn.cut = []; fn.low = null; return fn;
  };
  let oy = null, gy = null;
  const allM = ov.concat(gv);
  if (BRK) { gy = mBand(gv, 0.74, 0.90); oy = mBand(ov, 0.12, 0.36); }
  else if (allM.length >= 2) {
    // 적자 회사는 이익률이 한 분기만 -989% 로 튀기도 한다. 그걸 축에 그대로
    // 반영하면 나머지 스무 분기가 한 줄로 눌려 아무것도 안 보인다. 축은
    // -100%~100% 안쪽 값들로만 잡고, 벗어난 점은 가장자리에 붙이되 **숫자는
    // 실제 값을 적는다** — 눌러 담되 속이지는 않는다.
    // 회원님 12/10: 이익률은 -10% 밑은 큰 의미가 없고 100% 위는 오류 같은 값 — 축은 -10%~100% 안에서만 잡고
    // 그 밖의 점은 가장자리(점선)에 붙인다. 숫자는 실제 값을 적는다.
    const OPM_LO = -0.10, OPM_HI = 1.0;
    const all = allM;
    const mn = Math.max(OPM_LO, Math.min(...all));
    // 모든 분기가 -10% 밑(적자 바이오 — 프로티나 12/21)이면 mx 가 mn 보다 작아져 축이 뒤집혔다 — 둘을 같게 둔다
    const mx = Math.max(mn, Math.min(OPM_HI, Math.max(...all)));
    const span = (mx - mn) || 0.04;
    // 이익률 선은 아래쪽 절반쯤을 지나게 — 막대 꼭대기의 매출 숫자와 부딪히지 않게(회원님 10/31 가독성)
    // GPM 이 같이 있으면 두 선을 다 담느라 위를 덜 비운다.
    // -10% 밑 점은 YoY 처럼 아래 띠(25%)에 눌러 담는다(-100% 까지) — 한 줄로 납작해지지 않고 오르내림은 보이게.
    const low = Math.max(-1, Math.min(...all)), hasLow = low < OPM_LO;
    const lo = hasLow ? OPM_LO : mn - span * 0.25, hi = mx + span * (GP.length ? 0.45 : 1.15), BAND = hasLow ? 0.25 : 0;
    const pos = v => {
      v = Math.min(OPM_HI, v);
      if (v >= lo) return BAND + (1 - BAND) * (Math.min(hi, v) - lo) / (hi - lo);
      return BAND * (Math.max(low, v) - low) / ((OPM_LO - low) || 1);
    };
    oy = v => BASE1 - (BASE1 - T1) * pos(v);
    oy.lo = lo; oy.hi = hi; oy.mn = mn; oy.mx = mx; oy.low = hasLow ? low : null;
    oy.cut = [hasLow ? OPM_LO : null, all.some(v => v > OPM_HI) ? OPM_HI : null].filter(v => v != null);
    if (GP.length >= 2) gy = oy;
  }
  if (opm.length < 2 && !GP.length) oy = null;     // 이익률 점이 하나뿐이면 축을 안 만든다
  // 숫자 자리(GPM 이 있을 때) — 막대 숫자·다른 선 숫자와 안 겹치는 첫 자리. 분기 이름 줄로는 내려가지 않는다. 숫자는 빼지 않는다.
  const PL = [];
  const lbx = (x, y, t, fs) => { const w = String(t).length * fs * 0.58; return [x - w / 2, y - fs * 0.8, x + w / 2, y + fs * 0.2]; };
  const lhit = (a, b) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 1 && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 1;
  const lpick = (x, t, fs, cands) => {
    const ok = cands.filter(y => y > T1 - 30 && y < BASE1 - 6), cs = ok.length ? ok : [cands[0]];
    let best = cs[0], bs = 1e9;
    cs.forEach((y, k) => { const b = lbx(x, y, t, fs), sc = PL.filter(p => lhit(b, p)).length * 100 + k; if (sc < bs) { bs = sc; best = y; } });
    PL.push(lbx(x, best, t, fs));
    return best;
  };
  // 매출 숫자 자리 — 네 자리(1,674)는 칸보다 넓다. 글씨를 줄이는 대신, 옆 숫자와 닿는 것만 한 칸 걸러 한 줄 위로 올린다.
  const revB = pts.map(p => ry(Math.max(sc(p[1]), 0)) - 6), rw = pts.map(p => netEm(fmtN(sc(p[1]))) * 14 - 1);
  const revY = revB.map((y, i) => {
    if ((pts.length - 1 - i) % 2 === 0 || !rw.some(w => w > step * 1.2)) return y;
    const near = [i - 1, i + 1].filter(k => revB[k] != null && (rw[i] + rw[k]) / 2 > step + 1).map(k => revB[k]).sort((a, b) => b - a);
    near.forEach(b => { if (Math.abs(b - y) < 11.5) y = b - 12; });
    return y;
  });
  if (GP.length && revOn) pts.forEach((p, i) => PL.push(lbx(cx(i), revY[i], fmtN(sc(p[1])), 14)));
  const gpTy = {};
  if (gy) GP.forEach(o => { const y = gy(o[1]); gpTy[o[0]] = lpick(cx(o[0]), pcN(o[1]), 16, [y - 10, y - 29, y + 22, y - 48]); });
  const opmAt = {};
  // 이익률 점이 하나뿐이면 축(oy)을 안 만든다 — 그때 부르면 화면이 통째로 멈춘다.
  if (oy) opm.forEach(o => { opmAt[o[0]] = oy(o[1]); });
  const opmTy = {};
  if (oy && GP.length) opm.forEach(o => { const y = oy(o[1]); opmTy[o[0]] = lpick(cx(o[0]), pcN(o[1]), 16, [y + 22, y - 10, y + 41, y - 29, y + 60]); });
  else if (oy) opm.forEach(o => {
    const y = oy(o[1]), a = o[0] % 2 ? [y + 21, y - 10] : [y - 10, y + 21];
    // 바닥(분기 이름 줄)에 붙은 점은 숫자를 아래로 내리면 분기 이름과 겹친다 — 위로 엇갈려 올린다(프로티나 12/21)
    opmTy[o[0]] = a[0] > BASE1 - 4 ? (o[0] % 2 ? y - 30 : y - 10) : a[0];
  });

  let bars = '';
  if (revOn) pts.forEach((p, i) => {
    const v = sc(p[1]), y1 = ry(Math.max(v, 0)), h = Math.max(BASE1 - y1, 1), x = cx(i) - step * 0.34;   // 음수 매출은 바닥에(분기 이름 줄로 내려가 겹쳤다)
    // 이익률 선이 막대 꼭대기를 지나가는 자리에서는 숫자끼리 겹친다. 막대 안에
    // 넣어 보려 했더니 막대가 글자보다 좁아 잘렸다. 글자에 바탕색 테두리를 둘러
    // 무엇 위에 놓이든 읽히게 한다(paint-order).
    const bt = fmtN(v), ty = revY[i];   // 막대 바로 위. 네 자리 숫자가 옆 숫자와 닿을 때만 한 칸 걸러 한 줄 위로(revY)
    if (i === iE) {         // 가이던스 — 점선 테두리의 옅은 노란 막대, 숫자도 노랑
      bars += '<rect x="' + x.toFixed(1) + '" y="' + ry(v).toFixed(1) + '" width="' + (step * 0.68).toFixed(1) + '" height="' + h.toFixed(1) +
        '" style="fill:rgba(255,203,5,.22);stroke:#FFCB05;stroke-width:1.6;stroke-dasharray:5 3"/>' +
        '<text class="vn rev" x="' + cx(i).toFixed(1) + '" y="' + ty.toFixed(1) +
        '" text-anchor="middle" style="font-size:14px;font-weight:800;letter-spacing:-0.3px;fill:#FFCB05">' + bt + '</text>' +
        // 무엇인지 막대 위에 적는다(회원님 12/11) — 회사 전망이면 「가이던스」, 애널리스트 평균이면 「컨센」
        '<text x="' + cx(i).toFixed(1) + '" y="' + (T1 - 14) +   // 노란 띠 맨 위 — 옆 막대 숫자와 안 겹치게
        '" text-anchor="middle" style="font-size:12px;font-weight:800;fill:#FFCB05;paint-order:stroke;stroke:#0f1419;stroke-width:3px">' + (NQ[2] === 'cons' ? '컨센' : '가이던스') + '</text>';
      return;
    }
    bars += '<rect class="fb" data-q="' + esc(p[0]) + '" x="' + x.toFixed(1) + '" y="' + y1.toFixed(1) +
      '" width="' + (step * 0.68).toFixed(1) + '" height="' + h.toFixed(1) + '"/>' +
      '<text class="vn rev" x="' + cx(i).toFixed(1) +
      '" y="' + ty.toFixed(1) + '" text-anchor="middle" style="font-size:14px;font-weight:800;letter-spacing:-0.3px">' + bt + '</text>';
  });
  const rAxis = !revOn ? '' : [0, rmax / 2, rmax].map(v =>
    '<line class="fz" x1="' + L + '" y1="' + ry(v).toFixed(1) + '" x2="' + (W - R) +
    '" y2="' + ry(v).toFixed(1) + '"/>' +
    '<text class="fx" x="' + (L - 8) + '" y="' + (ry(v) + 5).toFixed(1) +
    '" text-anchor="end" style="font-size:' + axF(fmtN(v), L) + 'px">' + fmtN(v) + '</text>').join('');

  // 영업이익률 — 오른쪽 축. 값 언저리로 좁게 잡아야 등락이 보인다.
  let opmSvg = '', opmAxis = '';
  if (oy) {
    const lo = oy.lo, hi = oy.hi;
    // 가이던스 칸(iE)의 이익률은 노란 점선으로 따로 — 실제 선과 섞지 않는다
    const act = opm.filter(o => o[0] !== iE), oE = opm.find(o => o[0] === iE), oP = act[act.length - 1];
    opmSvg = '<path class="fl opm" d="' +
      act.map((o, j) => (j ? 'L' : 'M') + cx(o[0]).toFixed(1) + ',' + oy(o[1]).toFixed(1)).join(' ') +
      '"/>' + act.map(o =>
      '<circle class="dot opm" data-q="' + esc(pts[o[0]][0]) + '" cx="' + cx(o[0]).toFixed(1) + '" cy="' + oy(o[1]).toFixed(1) + '" r="3.5"/>' +
      '<text class="vn opm" x="' + cx(o[0]).toFixed(1) + '" y="' + opmTy[o[0]].toFixed(1) +
      '" text-anchor="middle" style="font-size:16px;font-weight:800">' + pcN(o[1]) + '</text>').join('') +
      (!oE ? '' : (oP && oP[0] === iE - 1 ? '<line x1="' + cx(oP[0]).toFixed(1) + '" y1="' + oy(oP[1]).toFixed(1) + '" x2="' + cx(iE).toFixed(1) +
        '" y2="' + oy(oE[1]).toFixed(1) + '" style="stroke:#FFCB05;stroke-width:2;stroke-dasharray:4 3"/>' : '') +
        '<circle cx="' + cx(iE).toFixed(1) + '" cy="' + oy(oE[1]).toFixed(1) + '" r="4.2" style="fill:#FFCB05;stroke:#0f1419;stroke-width:1.2"/>' +
        '<text class="vn" x="' + cx(iE).toFixed(1) + '" y="' + opmTy[iE].toFixed(1) +
        '" text-anchor="middle" style="font-size:16px;font-weight:800;fill:#FFCB05;paint-order:stroke;stroke:#0f1419;stroke-width:3px">' + pcN(oE[1]) + '</text>');
    const tk = oy.mx > oy.mn ? [oy.mn, oy.mx] : [oy.mn];   // 둘이 같으면 눈금 하나만(겹쳐 찍히던 것)
    if (oy.mn < 0 && oy.mx > 0 && Math.abs(oy(0) - oy(oy.mn)) > 18 && Math.abs(oy(0) - oy(oy.mx)) > 18) tk.splice(1, 0, 0);
    if (oy.low != null && Math.abs(oy(oy.low) - oy(oy.mn)) > 18) tk.unshift(oy.low);   // 눈금끼리 겹치면 뺀다
    opmSvg = oy.cut.map(v => '<line x1="' + L + '" y1="' + oy(v).toFixed(1) + '" x2="' + (W - R) + '" y2="' + oy(v).toFixed(1) +
      '" style="stroke:rgba(255,140,66,.45);stroke-dasharray:4 4"/>').join('') + opmSvg;
    opmAxis = tk.map(v =>
      '<text class="fx' + (GP.length && !BRK ? (opm.length ? '' : ' gpm') : ' opm') + '" x="' + (W - R + 8) + '" y="' + (oy(v) + 5).toFixed(1) + '" style="font-size:15px">' +
      pcN(v) + '</text>').join('');
  }
  // GPM 선(회색) — 잘랐으면 위 띠에 제 축(최저·최고), 안 잘랐으면 OPM 과 같은 축
  let gpmSvg = '';
  if (gy && GP.length >= 2) {
    gpmSvg = '<path class="fl gpm" d="' + GP.map((o, j) => (j ? 'L' : 'M') + cx(o[0]).toFixed(1) + ',' + gy(o[1]).toFixed(1)).join(' ') + '"/>' +
      GP.map(o => '<circle class="dot gpm" data-q="' + esc(pts[o[0]][0]) + '" cx="' + cx(o[0]).toFixed(1) + '" cy="' + gy(o[1]).toFixed(1) + '" r="3.5"/>' +
        '<text class="vn gpm" x="' + cx(o[0]).toFixed(1) + '" y="' + gpTy[o[0]].toFixed(1) +
        '" text-anchor="middle" style="font-size:16px;font-weight:800">' + pcN(o[1]) + '</text>').join('');
    if (BRK) opmAxis += (gy.mx > gy.mn ? [gy.mn, gy.mx] : [gy.mn]).map(v =>
      '<text class="fx gpm" x="' + (W - R + 8) + '" y="' + (gy(v) + 5).toFixed(1) + '" style="font-size:15px">' + pcN(v) + '</text>').join('');
  }
  // 선 끝 이름표(회원님 12/21 — 사업부 Breakdown 처럼): 오른쪽 축 눈금 바깥(EX 자리)에 매출 / GPM / OPM. 서로 붙으면 위아래로 민다.
  const EX = Math.floor(W * 0.055);
  const nowI2 = iE >= 0 ? iE - 1 : n - 1;
  const endL = revOn ? [[ry(sc(pts[nowI2][1])) + 12, '매출', 'rev']] : [];
  if (gy && GP.length >= 2) endL.push([gy(GP[GP.length - 1][1]) + 5, 'GPM', 'gpm']);
  const oLast = opm.filter(o => o[0] !== iE).pop();
  if (oy && oLast) endL.push([oy(oLast[1]) + 5, 'OPM', 'opm']);
  endL.sort((a, b) => a[0] - b[0]);
  for (let k = 1; k < endL.length; k++) endL[k][0] = Math.max(endL[k][0], endL[k - 1][0] + 20);
  const endSvg = endL.map(e => '<text class="fend ' + e[2] + '" data-fin="' + e[2] + '" x="' + (W + 2) + '" y="' + Math.min(e[0], BASE1 - 2).toFixed(1) + '">' + e[1] + '</text>').join('');
  const svgOpen = H => '<svg viewBox="0 0 ' + (W + EX) + ' ' + H + '" class="finsvg endlab" style="--k:' + ((W + EX) / W).toFixed(4) + '"';

  /* ── (2) 매출 성장률 (YoY) ───────────────────────────────── */
  const have = yoy.map((v, i) => v == null ? null : [i, v]).filter(Boolean);
  let yoySvg = '';
  if (have.length >= 2) {
    const H2 = 300, T2 = 36, BASE2 = H2 - B;     // 성장률이 잘 보이게 키웠다(회원님 10/31)
    const vs = have.map(o => o[1]);
    const M = yoyMap(vs, vs.slice(-12)), lo = M.lo, hi = Infinity;
    const gy = v => BASE2 - (BASE2 - T2) * M.pos(v);
    const yTy = o => { const y = gy(o[1]), dn = (o[1] < 0 && o[1] >= lo) || o[1] > hi;
      return dn && y + 21 < BASE2 - 4 ? y + 21 : y - 10; };   // 바닥 가까운 음수는 위로 — 아래로 내리면 분기 이름과 겹쳤다(론자 2H24 -3%, 12/22)
    const ticks = M.ticks;
    const axis = M.breaks.map(v => '<line x1="' + L + '" y1="' + gy(v).toFixed(1) + '" x2="' + (W - R) + '" y2="' + gy(v).toFixed(1) +
      '" style="stroke:rgba(255,255,255,.35);stroke-dasharray:4 4"/>').join('') + ticks.map(v =>
      '<line class="' + (v === 0 ? 'fzero' : 'fz') + '" x1="' + L + '" y1="' + gy(v).toFixed(1) +
      '" x2="' + (W - R) + '" y2="' + gy(v).toFixed(1) + '"/>' +
      '<text class="fx" x="' + (L - 8) + '" y="' + (gy(v) + 5).toFixed(1) +
      '" text-anchor="end" style="font-size:' + axF(pcN(v), L) + 'px">' + pcN(v) + '</text>').join('');
    // E칸(가이던스)은 실선에서 빼고 직전 실적 점에서 점선으로 잇는다
    const act = have.filter(o => o[0] !== iE), hE = have.find(o => o[0] === iE), hP = act[act.length - 1];
    const eSvg = !hE ? '' : (hP && hP[0] === iE - 1 ? '<line x1="' + cx(hP[0]).toFixed(1) + '" y1="' + gy(hP[1]).toFixed(1) + '" x2="' + cx(iE).toFixed(1) +
        '" y2="' + gy(hE[1]).toFixed(1) + '" style="stroke:#FFCB05;stroke-width:2.6;stroke-dasharray:6 4"/>' : '') +
      '<circle cx="' + cx(iE).toFixed(1) + '" cy="' + gy(hE[1]).toFixed(1) + '" r="4.6" style="fill:#FFCB05;stroke:#0f1419;stroke-width:1.2"/>' +
      '<text class="vn yoy" x="' + cx(iE).toFixed(1) + '" y="' + yTy(hE).toFixed(1) +
      '" text-anchor="middle" style="font-size:16px;font-weight:800;fill:#FFCB05">' + pcN(hE[1]) + '</text>';
    yoySvg = '<div class="finhead sub">매출 성장률 <span class="dim">(YoY)</span></div>' +
      '<div class="finbox">' + svgOpen(H2) + qAttr(pts.map(p => p[0]), L, step) + '>' + qBand(BASE2) + band(BASE2, T2) + axis +
      '<path class="fl yoy" d="' +
      act.map((o, j) => (j ? 'L' : 'M') + cx(o[0]).toFixed(1) + ',' + gy(o[1]).toFixed(1)).join(' ') +
      '" style="stroke-width:2.6"/>' + act.map(o =>
        '<circle class="dot yoy" data-q="' + esc(pts[o[0]][0]) + '" cx="' + cx(o[0]).toFixed(1) + '" cy="' + gy(o[1]).toFixed(1) + '" r="3.8"/>' +
        '<text class="vn yoy" x="' + cx(o[0]).toFixed(1) + '" y="' + yTy(o).toFixed(1) +
        '" text-anchor="middle" style="font-size:16px;font-weight:800' + (o[1] < 0 ? ';fill:#5fb3ff' : '') + '">' + pcN(o[1]) + '</text>').join('') +
      eSvg + mkSvg(H2, T2) + xlab(H2) + axHit(pts.map(p => p[0]), L, step, H2 - B, B) + '</svg></div>';
  }

  const per = f.freq === 'H' ? '반기' : '분기';
  const notes = [];
  // 반기만 내는 회사다. 홍콩에 특히 많지만 홍콩만은 아니므로 시장을 못박지 않는다.
  if (f.freq === 'H') notes.push('이 회사는 반기로만 공시합니다');
  if (pts.length - (iE >= 0 ? 1 : 0) < 8) notes.push('받을 수 있었던 건 ' + (pts.length - (iE >= 0 ? 1 : 0)) + '개뿐입니다');
  // E칸 설명 글씨는 두지 않는다(회원님 12/11 — 범례·노트는 전처럼)

  return '<div class="finwrap">' +
    '<div class="finhead">' + per + ' 실적' +
    '<span class="dim">(단위: ' + esc(U.ko) + ')</span>' +
    (notes.length ? '<span class="warn">' + notes.join(' · ') + '</span>' : '') + '</div>' +
    '<div class="finbox">' + svgOpen(H1) + qAttr(pts.map(p => p[0]), L, step) + '>' +
    qBand(BASE1) + band(BASE1, T1) + rAxis + bars + mkSvg(H1, T1, 1) + gpmSvg + opmSvg + opmAxis + endSvg + xlab(H1) + axHit(pts.map(p => p[0]), L, step, H1 - B, B) + '</svg></div>' +
    '<div class="finlegend">' + [['rev', '매출', 1], ['gpm', 'GPM', GP0.length >= 2], ['opm', 'OPM', opm0.length >= 1]].map(([k, t, on]) => !on ? '' :
      '<span class="lg fintg ' + k + (FIN_OFF.has(k) ? ' off' : '') + '" data-fin="' + k + '">' + t + '</span>').join('') + '</div>' +
    yoySvg +
    '<div class="finlegend"><span class="lg yoy">매출 성장률 (YoY)</span>' +
    '<span class="src">' + (f.opmNote ? esc(f.opmNote) + ' · ' : '') + '출처 ' + (SRC_KO[f.src || 'sec'] || '회사 공시') + '</span></div></div>';
}
function closeModal() {
  document.getElementById('mdBack').hidden = true; mdKey = mdTop = null;
  document.getElementById('mdBack').classList.remove('mdwait');
  if (MDP) { MDP.it = null; const f = MDP.end; MDP.end = null; if (f) f(); }      // 덜 그린 것은 그만두고, 미뤄 둔 달력 옮기기만 지금
}
document.getElementById('mdClose').onclick = closeModal;
document.getElementById('mdX').onclick = () => closeModal();
document.getElementById('mdBack').onclick = e => {
  if (e.target.id === 'mdBack') closeModal();
};
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });

/* ── 이벤트 위임 ──────────────────────────────────────────── */
document.addEventListener('click', e => {
  const more = e.target.closest('.more');
  if (more) {
    const k = more.dataset.key;
    expanded.has(k) ? expanded.delete(k) : expanded.add(k);
    renderCal();
    return;
  }
  const chk = e.target.closest('[data-mchk]');
  if (chk) { toggleMarket(chk.dataset.mchk); return; }
  if (e.target.closest('#fdMeta')) { document.getElementById('feed').classList.toggle('all'); return; }

  const fd = e.target.closest('.fd');
  if (fd) { openModal(fd.dataset.key, fd.dataset.date); return; }
  const chipEl = e.target.closest('.chip');
  if (chipEl) {
    openModal(chipEl.dataset.key, chipEl.dataset.date);
    return;
  }
  const tr = e.target.closest('#tBody tr');
  if (tr) { openModal(tr.dataset.key, tr.dataset.date); return; }

  const grow = e.target.closest('.grow');
  if (grow) { openModal(grow.dataset.key, grow.dataset.date); return; }

  // 월차 한 줄 — 차트는 여기서 펼치지 않고 회사 상세창에서만 본다.
  const viewButton = e.target.closest('[data-mnview]');
  if (viewButton) {
    mnView = viewButton.dataset.mnview;
    document.querySelectorAll('[data-mnview]').forEach(b => b.setAttribute('aria-selected', String(b === viewButton)));
    renderMonthly(); return;
  }
  const newsMore = e.target.closest('#mnTop [data-mnnews]');
  if (newsMore) { mnNewsOpen = !mnNewsOpen; renderMonthly(); return; }
  const newsGo = e.target.closest('#mnTop [data-mngo]');
  if (newsGo) { mnGoTo(newsGo.dataset.mngo); return; }
  const hotTab = e.target.closest('#mnTop [data-mnhot]');
  if (hotTab) { mnHotTab = hotTab.dataset.mnhot; renderMonthly(); return; }
  if (e.target.closest('#mnTop [data-mnhotmore]')) {
    mnHotOpen = !mnHotOpen; renderMonthly();
    if (!mnHotOpen) document.getElementById('mnTop').scrollIntoView({block:'start'});
    return;
  }
  const ovq = e.target.closest('#mnList [data-mnov]');
  const ova = e.target.closest('#mnList [data-mnova]');
  if (ova) { mnOvArea = !!ova.dataset.mnova; renderMonthly(); return; }
  if (ovq) { mnOvDir = ovq.dataset.mnov; renderMonthly(); return; }
  const formB = e.target.closest('#mnList [data-mnform]');
  if (formB) { mnForm = formB.dataset.mnform; renderMonthly(); return; }
  if (e.target.closest('#mnList [data-mny5more]')) {
    mnY5Open = !mnY5Open; renderMonthly();
    if (!mnY5Open) document.getElementById('mnList').scrollIntoView({block:'start'});
    return;
  }
  const quick = e.target.closest('#mnList [data-mnquick]');
  if (quick) { mnQuickSort(quick.dataset.mnquick); return; }
  const monthlySort = e.target.closest('#mnList [data-mnsort]');
  if (monthlySort) { mnHeaderSort(monthlySort.dataset.mnsort); return; }
  const mrow = e.target.closest('#mnTop [data-mcode], #mnList [data-mcode]');
  if (mrow && !e.target.closest('.mpdf')) {
    openMonthly(mrow.dataset.mcode);
    const period = mrow.dataset.mperiod;
    if (period) {
      const value = mnHeatValue(mnHeatRows(mrow.dataset.mcode).get(period));
      const note = document.createElement('div');
      note.className = 'note';
      note.textContent = period + ' · ' + (value === null ? mnHeatReason(mrow.dataset.mcode, period) + ' — 미공시 여부는 확인되지 않았습니다.' : '전년동월비 ' + (Math.round(value * 10) / 10) + '% (표에는 정수 반올림)');
      const n = MNUM[mrow.dataset.mcode];
      const evidence = n && n.evidence && n.evidence[period];
      if (evidence && /^https?:\/\//.test(evidence.source)) {
        const link = document.createElement('a');
        link.href = evidence.source; link.target = '_blank'; link.rel = 'noopener';
        link.className = 'mpdf'; link.textContent = ' · 이 달 원자료 ↗';
        note.append(link);
      }
      const k = 'jp:' + mrow.dataset.mcode;
      mdTop = [k, note];
      if (D_FULL && coReady(k)) mdTopUp(k);            // 아니면 자료가 와서 창이 그려질 때 붙는다(mdKey 가 k 인 동안)
    }
    return;
  }

  const bar = e.target.closest('[data-dw]');
  if (bar) {
    const d = parse(bar.dataset.dw);
    go(iso(new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay()+6)%7))));
    document.getElementById('cal').scrollIntoView({ behavior:'smooth', block:'center' });
  }
});

document.querySelectorAll('#tAll thead th[data-k]').forEach(th => {
  th.onclick = () => {
    const k = +th.dataset.k;
    sortDir = (k === sortKey) ? -sortDir : 1;
    sortKey = k;
    document.querySelectorAll('#tAll thead th').forEach(x => x.classList.remove('asc','desc'));
    th.classList.add(sortDir === 1 ? 'asc' : 'desc');
    th.querySelector('.ar').textContent = sortDir === 1 ? '▴' : '▾';
    renderTable();
  };
});

/* 업종·거래소·분기 후보는 지금 보고 있는 시장의 데이터에서 뽑는다.
   일본 업종 36종을 미국 탭에서 고르게 두면 아무것도 안 걸린다. */
function fillFilters() {
  if (!document.getElementById('fSector')) return;        // 전체 종목 표는 지웠다(11/29)
  const opts = i => [...new Set(VIEW.map(r => r[i]).filter(Boolean))].sort();
  for (const [id, arr, all] of [['fSector', opts(5), '전체 업종'],
                                ['fMarket', opts(6), '전체 거래소'],
                                ['fKind', opts(4), '전체 분기']]) {
    const sel = document.getElementById(id), keep = sel.value;
    sel.innerHTML = '<option value="">' + all + '</option>' +
      arr.map(v => '<option value="' + esc(v) + '">' + esc(v) + '</option>').join('');
    if (arr.includes(keep)) sel.value = keep;
    sel.hidden = !arr.length;
  }
}
for (const id of ['fSector','fMarket','fKind'])
  if (document.getElementById(id)) document.getElementById(id).onchange = renderTable;

/* 규모 필터는 캘린더·표에 함께 걸리므로 전체를 다시 그린다. */
capSel.onchange = () => { expanded.clear(); renderAll(); };

/* 규모 필터가 무엇을 감췄고 무엇을 통과시켰는지 — **화면에는 안 낸다.**
   회원님이 뜻을 알고 계셔서 지우라고 하셨다(그 줄 하나가 캘린더 위를 다 먹었다).
   대신 콘솔에 남긴다. 조용히 없애지는 않는다 — 왜 걸렀는데 아직 많은지,
   왜 껍데기 회사가 남아 있는지 따질 자리는 있어야 한다.
   개발자 도구 콘솔에서 capReport() 를 치면 그때 숫자가 나온다. */
function capReport() {
  if (!capMin()) return '규모 필터가 꺼져 있습니다.';
  const shown = onMkts(), hid = {}, thru = {};
  for (const r of ROWS) {
    if (!shown.includes(r[9]) || r[11]) continue;
    const box = CAP_INLINE.has(r[9]) ? hid : thru;
    (box[r[9]] = box[r[9]] || new Set()).add(r[1]);
  }
  return shown.map(m =>
    MKT[m].ko + ' 숨김 ' + (hid[m] ? hid[m].size : 0) +
    '종목 · 시총 미수집이라 통과 ' + (thru[m] ? thru[m].size : 0) + '종목').join(' / ');
}
function renderCapNote() {}
if (document.getElementById('q')) document.getElementById('q').oninput = renderTable;
for (const id of ['tBig','tFuture']) if (document.getElementById(id)) document.getElementById(id).onchange = renderTable;
for (const id of ['mnQ', 'mnCap', 'mnNum', 'mnSort']) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(id === 'mnQ' ? 'input' : 'change', renderMonthly);
}

/* ── 시장 탭 ──────────────────────────────────────────────── */
/* 나라 고르기는 캘린더 위 한 줄뿐이다(회원님 12/24 — 두 번 나오던 것을 합침).
   전부 켜져 있을 때 누르면 그 나라만 남고, 그다음부터는 누를 때마다 더하고 뺀다. 다 끄면 전부 켠다. */
function toggleMarket(m) {
  if (picked.size === LIVE.length) picked = new Set([m]);
  else picked.has(m) ? picked.delete(m) : picked.add(m);
  if (!picked.size) picked = new Set(LIVE);
  refresh();
}
function refresh() {
  expanded.clear(); reslice(); fillFilters(); fillWeeks(); renderAll();
}
function renderTabs() {
  document.getElementById('calMkts').innerHTML = MKTS.map(m =>
    '<button class="mp' + (picked.has(m.id) ? ' on' : '') + '" data-mchk="' + m.id + '"' +
    (m.has ? '' : ' disabled title="아직 수집하지 않았습니다"') + '>' +
    FL(m.id) + ' ' + esc(m.ko) + (m.has ? '<span class="n">' + m.count.toLocaleString() + '</span>' : '') + '</button>').join('');
}

/* ── 요약 카드 ────────────────────────────────────────────── */
function renderCards() {
  const days = [...byDate.keys()].filter(d => byDate.get(d).length);
  const busiest = days.reduce((a, d) =>
    byDate.get(d).length > (a ? byDate.get(a).length : 0) ? d : a, '');
  const big = VIEW.filter(noteOf).length;
  const cards = [
    ['수집 발표', VIEW.length.toLocaleString(), ''],
    ['발표일 수', days.length.toLocaleString(), ''],
    ['주목종목 발표', big.toLocaleString(), ''],
    ['최다 발표일', busiest
      ? busiest + ' · ' + byDate.get(busiest).length.toLocaleString() + '건' : '—', 'sm'],
  ];
  const cardsEl = document.getElementById('cards');          // 요약 카드는 화면에서 뺐다(회원님 11/03)
  if (cardsEl) cardsEl.innerHTML = cards.map(c =>
    '<div class="card"><div class="k">' + c[0] + '</div>' +
    '<div class="v ' + c[2] + '">' + c[1] + '</div></div>').join('');

}

/* ── 출처와 수집 구멍 ─────────────────────────────────────── */
/* 수집 구간에 구멍이 있으면 숨기지 않고 적는다. 빈 칸이 '발표가 없는 날'인지
   '아직 못 받은 날'인지 구분되지 않으면 캘린더를 믿을 수 없다. */
function renderFoot() {
  if (!document.getElementById('srcLink')) return;        // 맨 아래 출처·설명 글은 지웠다(11/29)
  document.getElementById('srcLink').innerHTML =
    '출처 ' + D.sources.map(s => FL(s.mkt) + ' ' + esc(s.name) +
      ' <a href="' + esc(s.url) + '" target="_blank" rel="noopener">↗</a>').join(' · ') +
    '<br>';

  let out = '';
  for (const m of LIVE) {
    const ds = D.okDays[m];
    if (!ds || !ds.length) continue;
    const gaps = [];
    for (let d = ds[0]; d <= ds[ds.length - 1]; d = addDays(d, 1)) {
      if (!okSet[m].has(d)) gaps.push(d);
    }
    if (gaps.length) {
      out += FL(m) + ' ' + MKT[m].ko + ' 미수집 ' + gaps.length + '일 (' +
        (gaps.length > 12 ? gaps.slice(0, 12).join(', ') + ' 외 ' + (gaps.length - 12) + '일'
                          : gaps.join(', ')) + ')<br>';
    }
  }
  for (const m of MKTS.filter(x => !x.has)) {
    out += FL(m.id) + ' ' + m.ko + ' — 아직 수집하지 않았습니다. <b>python ' +
           m.scraper + '</b> 을 돌리면 채워집니다.<br>';
  }
  if (out) out += '캘린더에는 <b>미수집 구간</b>으로 표시됩니다.<br>';

  // 홍콩이 '내일부터 텅 빈' 이유. 못 받은 게 아니라 아직 나오지 않은 것이다.
  for (const m of LIVE) {
    if (!PAST_ONLY.has(m) || !lastOk[m] || !picked.has(m)) continue;
    // 시장 이름(일본·미국·홍콩)은 셋 다 받침으로 끝나므로 조사는 '은'이다.
    out += FL(m) + ' ' + MKT[m].ko + '은 <b>이미 나온 공시</b>를 모읍니다. ' +
      lastOk[m] + ' 까지가 지금 가진 전부이고, 그 뒤는 못 받은 게 아니라 ' +
      '<b>아직 공시가 없는 것</b>입니다. ' +
      ((D.noAuto || []).includes(m) ? '자동 수집은 아직 없어 손으로 다시 받을 때 채워집니다.<br>' : '회사가 발표하면 그날 채워집니다.<br>');
  }
  document.getElementById('gapNote').innerHTML = out;
}

/* ── 종목 바로 찾기 ────────────────────────────────────────────
   아래 표의 검색칸(#q)과 하는 일이 다르다. 그쪽은 **보고 있는 것 안에서** 거른다 —
   탭이 미국이면 일본 회사는 안 나오고, 규모 필터에 걸린 회사도 안 나온다.
   여기 것은 **가진 종목 전부**에서 찾아 곧장 그 회사 창을 연다.

   한 종목이 여러 날에 걸릴 수 있으므로(분기마다 한 줄) 종목당 한 줄만 보이고,
   **오늘에 가장 가까운 발표**를 대표로 쓴다 — 지금 궁금한 건 대개 그것이다. */
/* 초성(1/2 회원님) — 'ㅁㅇㅋ' 만 쳐도 마이크로소프트. 한글이 아닌 글자는 그대로 둔다. */
const choOf = s => s.replace(/[\s()·.,&-]/g, '').replace(/[가-힣]/g, c => 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'[(c.charCodeAt(0) - 44032) / 588 | 0]);
const FIND = (() => {
  const best = new Map();
  for (const r of ROWS) {
    const k = keyOf(r), cur = best.get(k);
    if (!cur || Math.abs(parse(r[0]) - parse(D.today)) <
                Math.abs(parse(cur[0]) - parse(D.today))) best.set(k, r);
  }
  for (const r of NODATE) { const k = keyOf(r); if (!best.has(k)) best.set(k, r); }
  return [...best.entries()].map(([k, r]) => {
    const nt = NOTE[k];
    return { k, r, cap: r[11] || 0,
             // 찾는 말: 코드 · 한글명 · 원문 · 주목종목 영문명
             hay: (r[1] + ' ' + r[2] + ' ' + (r[7] || '') + ' ' + (nt ? nt[1] : ''))
                    .toLowerCase(),
             code: r[1].toLowerCase(), name: (r[2] || '').toLowerCase(),
             // 띄어쓰기를 뺀 것 — '비원메디슨' 으로 쳐도 '비원 메디슨' 이 나와야 한다(회원님 12/18)
             hayNs: (r[1] + r[2] + (r[7] || '') + (nt ? nt[1] : '')).toLowerCase().replace(/\s+/g, ''),
             nameNs: (r[2] || '').toLowerCase().replace(/\s+/g, ''),
             cho: choOf(r[2] || '') };
  });
})();

/* ── 시장 현황판(회원님 11/03) — D.board: 나라마다 지수·ETF + 업종 지수 타일. */
let bdMkt = '';
function bdDraw() {
  /* 업종 카드(12/24 회원님 「나」) — 왼쪽 위부터 3개월 지수 대비 강한 순. 카드 윗줄 색 = 상태(주도·꺾이는 중·바닥·하락), 선 = RS 1년.
     나라는 단추로 하나씩. 회사를 누르면 그 회사 창이 열린다. */
  const B = D.board || [], el = document.getElementById('board');
  if (!B.length) { el.innerHTML = '<p class="meta">주가를 아직 모으는 중입니다.</p>'; return; }
  const ms = B.map(g => g.m), G = B.find(g => g.m === bdMkt) || B[0];
  mktTabs('bdTabs', ms, G.m);
  const pct = v => v == null ? '—' : (v > 0 ? '+' : '') + (Math.abs(v) >= 10 ? Math.round(v) : v.toFixed(1)) + '%';
  const cls = v => v == null ? '' : v >= 0 ? 'up' : 'dn';
  const ST = t => {
    const w = t.wb || 0;
    if (t.st === 'lead') return ['#ff5c5c', '주도'];
    if (t.st === 'fade') return ['#FFB020', '꺾이는 중'];
    if (t.st === 'turn') return ['#7FD1A4', w > 0 ? '반등 시작' : '바닥 다지는 중'];
    return ['#4c9aff', w < 0 ? (-w <= 4 ? '하락 초입' : '하락 ' + (-w) + '주째') : '힘 빠지는 중'];
  };
  const spark = a => {
    if (!a || a.length < 2) return '<svg></svg>';
    const W = 380, H = 44, lo = Math.min(...a), hi = Math.max(...a);
    const pts = a.map((v, i) => (i / (a.length - 1) * W).toFixed(1) + ',' + (H - 3 - (v - lo) / ((hi - lo) || 1) * (H - 6)).toFixed(1)).join(' ');
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none"><polyline fill="none" stroke="' + (a[a.length - 1] >= a[0] ? '#ff5c5c' : '#4c9aff') +
      '" stroke-width="2.2" vector-effect="non-scaling-stroke" points="' + pts + '"/></svg>';
  };
  el.innerHTML = '<div class="bdg">' + G.t.filter(t => !t.idx && t.q3 != null).sort((a, b) => b.q3 - a.q3).map(t => {
    const [c, sl] = ST(t);
    return '<div class="bdk" style="--c:' + c + '"><div class="t"><b>' + esc(t.n) + '</b><i class="' + cls(t.q3) + '">' + pct(t.q3) + '</i></div>' +
      '<div class="s"><b>' + sl + '</b><span>1개월 <i class="' + cls(t.q1) + '">' + pct(t.q1) + '</i></span><span>고점 -' + Math.abs(t.d52).toFixed(0) + '%</span></div>' + spark(t.rs) +
      '<div class="c">' + (t.ld || []).map(x => '<div data-bdk="' + esc(x[3]) + '" title="' + esc(x[0]) + ' · 비중 ' + x[1] + '%">' + esc(x[0]) + '<i class="' + cls(x[2]) + '">' + pct(x[2]) + '</i></div>').join('') + '</div></div>';
  }).join('') + '</div>';
}
document.getElementById('bdTabs').addEventListener('click', e => { const b = e.target.closest('[data-mt]'); if (b) { bdMkt = b.dataset.mt; bdDraw(); } });
document.getElementById('board').addEventListener('click', e => {
  const k = e.target.closest('[data-bdk]');
  if (k) { const x = FIND.find(f => f.k === k.dataset.bdk); if (x) openModal(x.k, x.r[0]); }
});

const fq = document.getElementById('fq'), fqList = document.getElementById('fqList');
let fqHits = [], fqAt = -1;

/* 코드가 딱 맞는 것 -> 이름이 그 말로 시작하는 것 -> 그냥 들어 있는 것.
   같은 등급이면 시총 큰 쪽. '소니' 를 쳤을 때 소니그룹이 먼저 와야 한다. */
function fqRank(x, q) {
  if (x.code === q) return 0;
  if (x.code.startsWith(q)) return 1;
  if (x.name.startsWith(q)) return 2;
  if (x.hay.includes(q)) return 3;
  const qn = q.replace(/\s+/g, '');
  if (!qn) return -1;
  if (/^[ㄱ-ㅎ]+$/.test(qn)) { const i = x.cho.indexOf(qn); return i < 0 ? -1 : i ? 3 : 2; }
  if (x.nameNs.startsWith(qn)) return 2;
  return x.hayNs.includes(qn) ? 3 : -1;
}
function fqSearch(q) {
  q = q.trim().toLowerCase();
  if (q.length < 1) return [];
  const out = [];
  for (const x of FIND) {
    const g = fqRank(x, q);
    if (g >= 0) out.push([g, -x.cap, x]);
  }
  out.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return out.slice(0, 8).map(t => t[2]);
}
function fqDraw() {
  if (!fqHits.length) {
    fqList.innerHTML = fq.value.trim()
      ? '<div class="fqnone">찾는 종목이 없습니다. 캘린더에 실린 기간 밖이거나 ' +
        '아직 수집하지 않은 종목일 수 있습니다.</div>' : '';
    fqList.hidden = !fq.value.trim();
    return;
  }
  fqList.innerHTML = fqHits.map((x, i) => {
    const r = x.r, dd = Math.round((parse(r[0]) - parse(D.today)) / 86400000);
    return '<div class="fqi' + (i === fqAt ? ' on' : '') + '" data-i="' + i + '">' +
      FL(r[9]) +
      '<span class="fqn">' + esc(r[2]) + '</span>' +
      '<span class="fqc">' + esc(r[1]) +
        (r[7] && r[7] !== r[2] ? ' · ' + esc(r[7]) : '') + '</span>' +
      '<span class="fqd">' + (!r[0] ? '발표일 미정' : r[0] +
        (dd === 0 ? ' · 오늘' : dd > 0 ? ' · D-' + dd : ' · ' + (-dd) + '일 전')) +
      '</span></div>';
  }).join('');
  fqList.hidden = false;
}
function fqClose() { fqList.hidden = true; fqAt = -1; }

/* 고른 종목의 창을 연다. 캘린더도 그 주로 옮겨 둔다 — 창을 닫았을 때
   엉뚱한 주가 남아 있으면 어디를 보고 있었는지 알 수 없다.
   그 시장이 꺼져 있으면 켜 준다. 안 그러면 옮겨 간 주가 비어 보인다. */
function fqOpen(i) { openHit(fqHits[i]); }
/* ── 실적 비교 — 회원님 12/8(docs/intent/compare.md) ─────────────────────
   "회사를 검색해서 매출을 올려 보고, 또 다른 회사를 올려 보고 — mil USD 로 통일해서 차트로 쫙 비교."
   회사 전체 · 사업부 한 줄 · 지역 한 줄을 골라 더한다. 숫자는 사이트가 가진 그대로(D.fin · D.seg · D.geo)이고
   **이 화면에서만** 그 분기의 평균 환율(D.fx, 1 USD = x 통화)로 달러로 바꾼다 — 다른 화면은 여전히 원래 통화.
   분기 칸은 달력 분기(사이트의 분기 이름이 이미 달력 기준이다). 반기만 내는 회사는 반기 끝 칸에 반기 값(분기로 안 쪼갠다).
   그림은 사업부 그림과 같은 함수(segLines) — 색·글씨·축이 상세창과 같다. 고른 것은 이 브라우저에 남는다. */
/* ── 실적 비교(회원님 12/8) ─────────────────────────────────────────────
   회사를 검색해 카드로 더하고, 카드 안의 단추(회사 전체 · 사업부 · 지역)를 눌러 선을 켜고 끈다 — 한 번 더 누르면 빠진다.
   위 단추로 지표(매출 · GP · GPM · OP · OPM · 매출 비중)와 YoY 를 고르고, 그림 밑 분기 줄을 끌어 기간을 고른다(axHit).
   숫자는 모두 mil USD — 그 분기 평균 환율(D.fx). 사이트의 '통화 환산 안 함' 원칙은 이 칸에서만 예외다.
   GP 는 페이지에 없다(33MB 가 더 커진다) — data/gp_q.json 을 필요할 때만 받는다(scrape_fin_intl.py 가 만든다). */
const CMP_MAX_LINES = 10;
const CMP_COLORS = ['#4DA6FF', '#FF8C42', '#FF5C7A', '#3FD9A0', '#B98CFF', '#FFD34D', '#5CE1E6', '#FF9ECF', '#A3E635', '#F5F5F5'];   // 비교 칸 전용 — 사이트 색보다 밝게(회원님 12/9 '색깔 확실하게')
const CMP_MET = [
  { id: 'rev', t: '매출', u: 'mil USD', kind: 'abs' },
  { id: 'gpm', t: 'GPM', kind: 'pct', tot: 1 },             // tot: 사업부·지역 줄을 골라도 그 회사 전사 값으로 그린다(회원님 12/9)
  { id: 'op', t: 'OP', kind: 'abs', tot: 1 },
  { id: 'opm', t: 'OPM', kind: 'pct', tot: 1 },
  { id: 'mix', t: '매출 비중', u: '사업부·지역이 회사 매출에서 차지하는 몫', kind: 'pct', part: 1 },
];
// 새로고침하면 빈 칸으로 연다 — 페이지가 스스로 새 빌드를 받을 때만 ES_KEEP 으로 이어진다(회원님 12/22)
const CS = Object.assign({ cos: [], m: ['rev', 'opm'], from: '', to: '' }, ES_KEEP.cmp || {});
let CMP_HIST = ES_KEEP.cmpHist || [];                        // 기간 확대 이력 — 오→왼으로 끌면 한 단계 전으로
function esState() {                                         // esStash 가 맡기는 것 — 지금 보고 있는 상태
  return { cmp: CS, cmpHist: CMP_HIST, finrg: FINRG, finusd: FINUSD, segstk: SEGSTK, pxlog: PXLOG };
}
CS.cos = (CS.cos || []).filter(c => c && c.k && Array.isArray(c.on));
// YoY 는 지표마다 따로 고른다 — 'rev_y' 처럼(회원님 12/9: '+YoY' 는 무엇의 YoY 인지 모호)
CS.m = (CS.m || []).filter((id, n, A) => A.indexOf(id) === n && CMP_MET.some(m => m.id === id.replace(/_y$/, '')));
const cmpQi = l => {
  let m = /^([1-4])Q(\d\d)$/.exec(l || '');
  if (m) return (2000 + +m[2]) * 4 + (+m[1] - 1);
  m = /^([12])H(\d\d)$/.exec(l || '');
  return m ? (2000 + +m[2]) * 4 + (m[1] === '1' ? 1 : 3) : null;
};
const cmpLab = i => (i % 4 + 1) + 'Q' + String(Math.floor(i / 4) % 100).padStart(2, '0');
function cmpFx(cur, i) {
  if (!cur || cur === 'USD') return 1;
  const R = (D.fx || {})[cur];
  if (!R) return null;
  const key = Math.floor(i / 4) + '-' + String((i % 4 + 1) * 3).padStart(2, '0');
  if (R[key]) return R[key];
  let best = null;                                           // 아직 안 끝난·안 받은 분기는 가장 가까운 앞 분기 평균으로
  Object.keys(R).sort().forEach(x => { if (x <= key) best = R[x]; });
  return best;
}
const cmpCur = k => (D.fin && D.fin[k] && D.fin[k].cur) || (k.startsWith('us:') ? 'USD' : k.startsWith('jp:') ? 'JPY' : k.startsWith('kr:') ? 'KRW' : null);
const cmpCoName = k => { const r = rowOfKey(k); return r ? r[2] : k; };
const cmpLineName = (k, it) => cmpCoName(k) + (it === 'tot' ? '' : ' · ' + it.slice(2));

/* GP 파일 — 한 번만 받는다. 못 받으면 GP·GPM 칸에 그렇다고 적는다. */
let GPQ = null, GPQ_ST = '';
function cmpLoadGP() {
  if (GPQ || GPQ_ST) return;
  GPQ_ST = 'loading';
  fetch('./data/gp_q.json?t=' + Math.floor(Date.now() / 36e5)).then(r => r.ok ? r.json() : Promise.reject(r.status))
    .then(j => { GPQ = Object.assign({}, j.q || {}, D.gpKr || {}); GPQ_ST = ''; cmpDraw(); })    // 한국 GP 는 페이지에 실려 온다(D.gpKr)
    .catch(() => { if (D.gpKr && Object.keys(D.gpKr).length) { GPQ = Object.assign({}, D.gpKr); GPQ_ST = ''; } else GPQ_ST = 'fail'; cmpDraw(); });
}

/* 선 하나의 분기 값 — Map(분기 번호 → {rev, op, gp, gpr, tot, h, sig}) mil USD. 못 그리면 이유 문자열. */
function cmpSeries(k, it) {
  const cur = cmpCur(k);
  if (cur !== 'USD' && !(D.fx || {})[cur]) return (cur || '통화') + ' 환율 없음';
  const out = new Map();
  const put = (lab, o) => {
    const i = cmpQi(lab);
    if (i == null) return;
    const half = /H/.test(lab), a = cmpFx(cur, i), b = half ? cmpFx(cur, i - 1) : a;
    if (!a || !b) return;
    const r = (half ? (a + b) / 2 : a) * 1e6, x = { h: half };
    Object.keys(o).forEach(q => { x[q] = o[q] == null ? null : (q === 'brk' || q === 'yo' || q === 'yoS' ? o[q] : o[q] / r); });
    out.set(i, x);
  };
  if (it === 'tot') {
    const f = D.fin && D.fin[k];
    if (!f || !f.points) return '실적 없음';
    if (f.freq === 'A') return '연간만 있음';
    const yu = f.yoyo && cur !== 'USD' ? usdYo(f.yoyo, cur) : f.yoyo || {}, mk = new Set((f.marks || []).map(m => m[0]));
    f.points.forEach(p => put(p[0], { rev: p[1], op: p[2], brk: mk.has(p[0]) ? 1 : 0, yo: yu[p[0]], yoS: p[0] in yu ? 1 : 0 }));
    const g = GPQ && GPQ[k];
    if (!g) {                                                // gp_q.json 에 없는 회사(유럽 손값) — 상세창 GPM 줄을 그대로
      const at = finGpm(k, f) || {};
      Object.keys(at).forEach(l => { const x = out.get(cmpQi(l)); if (x) { x.gp = at[l]; x.gpr = 1; } });
    }
    if (g && (g[0] || cur) === cur) {                       // GP 는 같은 소스의 매출과 짝지어 GPM 을 낸다
      g[2].forEach((v, n) => {
        const i = g[1] + n, x = out.get(i), fx = cmpFx(cur, i);
        if (v == null || !g[3][n] || !fx) return;
        const o = x || { h: false };
        o.gp = v / fx; o.gpr = g[3][n] / fx;
        if (!x) out.set(i, o);
      });
    }
  } else {
    const G = (it[0] === 's' ? D.seg : D.geo) || {}, S = G[k];
    const j = S ? (S.names || []).indexOf(it.slice(2)) : -1;
    if (j < 0) return '그 줄이 이제 없음';
    // 회사가 사업부를 다시 짠 분기(brk)는 1년 전과 견줄 수 없다. 다만 옆 줄 이름이 바뀌기만 해도 막으면
    // 반다이남코처럼 3년치 YoY 가 통째로 빈다(12/9 회원님). 그래서 '이 줄 자체가 바뀌었다'고 볼 때만 막는다:
    //   ① 생기거나 사라진 옆 줄이 회사 매출의 10% 넘게 크고(무라타 모듈 23% → 디바이스·모듈)
    //   ② 그 분기에 이 줄의 전 분기 대비 변화가 회사 전체 변화와 10%p 넘게 어긋날 때(무라타 컴포넌트 -24% vs 전체 +1%).
    const sum = v => v.reduce((s, x) => s + (x != null && x > 0 ? x : 0), 0);
    const y0 = (S.yoyo || {})[it.slice(2)] || {}, yS = cur !== 'USD' ? usdYo(y0, cur) : y0;   // 회사가 같은 기준으로 낸 전년비
    S.pts.forEach((p, n) => {
      const v = p.slice(1), tot = sum(v);
      let brk = false;
      const q = n > 0 ? S.pts[n - 1].slice(1) : null;
      if (q && v[j] != null && q[j] != null && q[j] > 0 && tot > 0) {
        const qt = sum(q);
        // 한두 칸 빈 것(수집 구멍·첫 분기)은 재편이 아니다 — 사라진 줄은 뒤 두 칸도 비어 있어야, 생긴 줄은 앞 두 칸이 다 비어 있어야 친다
        const P = (d, m) => { const r = S.pts[n + d]; return r ? r[m + 1] : undefined; };
        const gone = m => v[m] == null && q[m] != null && P(1, m) == null && P(2, m) == null;
        const born = m => v[m] != null && q[m] == null && n >= 2 && P(-2, m) == null;
        const churn = v.some((x, m) => m !== j && (gone(m) ? q[m] / qt > 0.10 : born(m) ? x / tot > 0.10 : false));
        // 옆 줄이 **사라지기만** 하고(새 줄 없음) 이 줄이 그 몫을 떠안지 않았으면 매각이다 — 이 줄은 그대로라 YoY 를 그린다
        // (앱러빈 2Q25: 앱 사업 매각, 광고 줄은 그대로인데 YoY 가 1년 통째로 비었다 · 회원님 12/10)
        const bornAny = v.some((x, m) => m !== j && born(m) && x / tot > 0.10);
        const goneV = q.reduce((s, x, m) => s + (m !== j && gone(m) && x > 0 ? x : 0), 0);
        const sold = !bornAny && goneV > 0 && v[j] - q[j] < goneV * 0.5;
        brk = churn && !sold && qt > 0 && Math.abs(v[j] / q[j] - tot / qt) > 0.10;
      }
      put(p[0], { rev: p[j + 1], tot: tot || null, brk: brk ? 1 : 0, yo: yS[p[0]], yoS: p[0] in yS ? 1 : 0 });
    });
  }
  return out.size ? out : '분기 값 없음';
}

/* 분기 선 → 반기 선. 두 분기가 다 있을 때만 더한다(반쪽을 반기라고 하지 않는다). 반기 회사 점은 그대로. */
function cmpHalf(d) {
  const out = new Map(), add = (x, y) => x == null || y == null ? null : x + y;
  d.forEach((x, i) => {
    if (x.h) { out.set(i, x); return; }
    const p = d.get(i - 1);
    if (i % 2 !== 1 || !p || p.h) return;
    out.set(i, { h: true, rev: add(p.rev, x.rev), op: add(p.op, x.op), gp: add(p.gp, x.gp), gpr: add(p.gpr, x.gpr), tot: add(p.tot, x.tot), brk: p.brk || x.brk ? 1 : 0 });
  });
  return out;
}

/* 카드 — 회사 하나. 줄마다 최근 분기 비중·매출(mil USD)·YoY. 매출·YoY 는 차트와 같은 cmpSeries 에서 가져온다(두 곳 숫자가 다르면 안 된다). */
const cmpOldOpen = new Set();
function cmpCard(c, ci, colorOf) {
  const k = c.k, r = rowOfKey(k), mk = k.split(':')[0];
  const val = (it, lab) => {
    const d = cmpSeries(k, it), i = cmpQi(lab);
    if (typeof d === 'string' || i == null) return ['—', '—'];
    const x = d.get(i), o = d.get(i - 4);
    let y = x && x.yoS ? x.yo : x && o && x.rev != null && o.rev > 0 ? x.rev / o.rev - 1 : null;
    if (x && !x.yoS) for (let t = i - 3; t <= i; t++) if ((d.get(t) || {}).brk) y = null;
    return [x && x.rev != null ? fmtN(x.rev) : '—', y == null ? '—' : '<span class="' + (y >= 0 ? 'up' : 'dn') + '">' + (y >= 0 ? '+' : '') + (Math.round(y * 100) || 0) + '%</span>'];
  };
  const row = (it, label, cls, cells) => {
    const on = c.on.includes(it);
    return '<button type="button" class="cmpr' + cls + (on ? ' on' : '') + '" data-ci="' + ci + '" data-it="' + esc(it) + '" aria-pressed="' + on + '" title="' + esc(label) + '"' +
      (on ? ' style="--c:' + colorOf(ci, it) + '"' : '') + '><span class="nm">' + esc(label) + '</span>' + cells + '</button>';
  };
  const last = (f => f && f.points && f.points.length ? f.points[f.points.length - 1] : null)(D.fin && D.fin[k]);
  const tv = last ? val('tot', last[0]) : ['—', '—'];
  let h = '<div class="cmpcard m-' + mk + '"><div class="cmphd">' + FL(mk) + '<b>' + esc(r ? r[2] : k) + '</b>' +
    '<span class="dim">' + esc(k.split(':')[1]) + '</span>' +
    '<button type="button" class="cmpx" data-cmpdel="' + ci + '">빼기</button></div>';
  h += row('tot', '회사 전체' + (last ? ' ' + last[0] : ''), ' tot', '<span></span><span></span><span>' + tv[0] + '</span><span>' + tv[1] + '</span>');
  [['s', D.seg, '사업부'], ['g', D.geo, '지역']].forEach(([p, G, lb]) => {
    const S = (G || {})[k];
    if (!S || !(S.names || []).length) return;
    let R = null;                                                // 가장 최근에 값이 있는 분기
    for (let n = S.pts.length - 1; n >= 0 && !R; n--) if (S.pts[n].slice(1).some(v => v != null)) R = S.pts[n];
    if (!R) return;
    const sum = R.slice(1).reduce((s, v) => s + (v != null && v > 0 ? v : 0), 0);
    const all = S.names.map((nm, j) => [nm, R[j + 1], j]).sort((a, b) => (b[1] || -1) - (a[1] || -1));
    const old = all.filter(x => x[1] == null), id = k + '|' + p, open = cmpOldOpen.has(id);
    h += '<div class="cmplb"><span>' + lb + ' ' + esc(R[0]) + '</span><span>비중 · 매출 · YoY</span></div>' +
      all.filter(x => x[1] != null).map(([nm, v]) => {
        const s = sum > 0 && v > 0 ? v / sum : null, t = val(p + ':' + nm, R[0]);
        return row(p + ':' + nm, nm, '', '<span class="w">' + (s == null ? '' : '<i style="width:' + Math.max(1, s * 100).toFixed(0) + '%"></i>') + '</span><span class="s">' +
          (s == null ? '—' : Math.round(s * 100) + '%') + '</span><span>' + t[0] + '</span><span>' + t[1] + '</span>');
      }).join('') +
      // 지금은 없는 줄(옛 사업부 이름) — 접어 두고, 언제까지 있었나를 적는다. 켜 둔 것은 접어도 보인다
      old.filter(x => open || c.on.includes(p + ':' + x[0])).map(([nm, , j]) => {
        let end = ''; S.pts.forEach(q => { if (q[j + 1] != null) end = q[0]; });
        return row(p + ':' + nm, nm, ' old', '<span class="o">' + (end ? end + '까지' : '값 없음') + '</span>');
      }).join('') +
      (old.length ? '<button type="button" class="cmpold" data-cmpold="' + esc(id) + '">옛 구분 ' + old.length + '개 ' + (open ? '▴' : '▾') + '</button>' : '');
  });
  return h + '</div>';
}

function cmpRange(lo, hi) {
  let a = cmpQi(CS.from), b = cmpQi(CS.to);
  if (CS.full) return [lo, hi];
  if (a == null || b == null || a > hi || b < lo) return [Math.max(lo, hi - 19), hi];          // 처음엔 최근 5년
  return [Math.max(lo, a), Math.min(hi, b)];
}
/* 그림 밑 분기 줄을 끌었을 때(axHit) — {a,b}: 그 기간으로 확대 · 'back': 한 단계 전(없으면 전체) · 'full': 전체. 모든 비교 그림이 같이 바뀐다. */
function cmpAx(o) {
  const st = (f, t, full) => { CS.from = f; CS.to = t; CS.full = full; };
  if (o === 'full') { CMP_HIST = []; st('', '', 1); }
  else if (o === 'back') { const p = CMP_HIST.pop() || ['', '', 1]; st(...p); }
  else {
    CMP_HIST.push([CS.from, CS.to, CS.full || 0]); if (CMP_HIST.length > 20) CMP_HIST.shift();
    st(cmpLab(cmpQi(o.a) - (/H/.test(o.a) ? 1 : 0)), cmpLab(cmpQi(o.b)), 0);       // 반기 칸은 그 반기의 첫 분기부터
  }
  cmpDraw();
}

const CMP_BAD = new Set();
function cmpDraw() {
  const box = document.getElementById('cmpCards'), out = document.getElementById('cmpOut'), ctl = document.getElementById('cmpCtl'), tabs = document.getElementById('cmpTabs');
  if (!box || !out) return;
  if (LZ && CS.cos.length) {                       // 담은 회사 자료를 받은 뒤 그린다. 못 받은 회사는 빈 채로 그린다(다시 담으면 다시 받는다)
    if (!D_FULL) return;                           // esFull 이 다시 부른다
    const miss = CS.cos.filter(c => !coReady(c.k) && !CMP_BAD.has(c.k));
    if (miss.length) { Promise.all(miss.map(c => coNeed(c.k).catch(() => CMP_BAD.add(c.k)))).then(cmpDraw); return; }
  }
  document.getElementById('cmpSec').classList.toggle('on', CS.cos.length > 0);
  // 선 목록과 색 — 켜진 단추 순서대로 색을 준다
  const lines = [];
  CS.cos.forEach((c, ci) => c.on.forEach(it => lines.push({ ci, k: c.k, it })));
  const colorOf = (ci, it) => { const n = lines.findIndex(l => l.ci === ci && l.it === it); return CMP_COLORS[(n < 0 ? 0 : n) % CMP_COLORS.length]; };
  box.innerHTML = CS.cos.map((c, ci) => cmpCard(c, ci, colorOf)).join('');
  // 지표 단추
  const mb = (id, t) => '<button type="button" class="cmpb' + (CS.m.includes(id) ? ' on' : '') + '" data-met="' + id + '">' + t + '</button>';
  ctl.innerHTML = CMP_MET.map(m => '<span class="cmppair">' + mb(m.id, m.t) +
    (m.id === 'mix' ? '' : mb(m.id + '_y', m.t + ' YoY')) + '</span>').join('');
  tabs.innerHTML = CS.cos.length ? '<button type="button" data-cmpclear="1">모두 비우기</button>' : '';
  if (!lines.length) {
    out.innerHTML = '';
    return;
  }
  const has = id => CS.m.includes(id) || CS.m.includes(id + '_y');
  const totOn = CMP_MET.some(m => m.tot && has(m.id));
  if (has('gpm')) cmpLoadGP();
  const data = lines.map(l => cmpSeries(l.k, l.it)), bad = [];
  // 전사 지표(GPM·OP·OPM)는 회사마다 한 줄 — 그 회사의 첫 줄 색을 쓴다
  const cos = [];
  lines.forEach((l, j) => { if (!cos.some(c => c.k === l.k)) cos.push({ k: l.k, col: CMP_COLORS[j % CMP_COLORS.length] }); });
  const cdata = totOn ? cos.map(c => cmpSeries(c.k, 'tot')) : [];
  // 반기만 내는 회사(론자·우시바이오)와 분기 회사(삼성바이오)를 한 그림에 두면 반기 값이 두 배로 보인다 — 하나라도 반기 회사면
  // 분기 회사의 두 분기를 더해 반기로 맞춘다(12/22 CDMO 비교). 「반기로 맞춤」 단추로 끄고 켠다.
  const anyH = [...data, ...cdata].some(d => typeof d !== 'string' && [...d.values()].some(x => x.h));
  const anyQ = [...data, ...cdata].some(d => typeof d !== 'string' && [...d.values()].some(x => !x.h));
  const HV = anyH && (!anyQ || CS.hv !== 0);          // 다 반기면 단추 없이 반기 칸으로
  if (anyH && anyQ) tabs.insertAdjacentHTML('afterbegin', '<button type="button" class="' + (HV ? 'on' : '') + '" data-cmphv="' + (HV ? 0 : 1) + '">반기로 맞춤</button>');
  if (HV) [data, cdata].forEach(A => A.forEach((d, j) => { if (typeof d !== 'string') A[j] = cmpHalf(d); }));
  let lo = Infinity, hi = -Infinity;
  [...data, ...cdata].forEach((d, j) => {
    if (typeof d === 'string') { if (j < lines.length) bad.push(cmpLineName(lines[j].k, lines[j].it) + ' — ' + d); return; }
    d.forEach((v, i) => { lo = Math.min(lo, i); hi = Math.max(hi, i); });
  });
  lo = Math.max(lo, cmpQi('1Q16'));
  if (!isFinite(lo) || hi < lo) {
    out.innerHTML = '<p class="cmpnote">그릴 값이 없습니다.' + (bad.length ? ' ' + esc(bad.join(' · ')) : '') + '</p>';
    return;
  }
  const [a, b] = cmpRange(lo, hi);
  const ix = [], labs = [];                                   // 칸마다의 분기 번호 — 반기로 맞추면 2·4분기 칸만(1H·2H)
  for (let i = a; i <= b; i++) if (!HV || i % 2) { ix.push(i); labs.push([HV ? (i % 4 === 1 ? '1H' : '2H') + cmpLab(i).slice(2) : cmpLab(i)]); }
  const n = ix.length;
  const metV = {
    rev: x => x.rev, op: x => x.op,
    gpm: x => x.gp != null && x.gpr > 0 ? x.gp / x.gpr : null,
    opm: x => x.op != null && x.rev > 0 ? x.op / x.rev : null,
    mix: x => x.tot && x.rev != null ? x.rev / x.tot : null,
  };
  const cells = [], skipped = [];
  const axL = niceMax(Math.max(1, ...[...data, ...cdata].flatMap(d => typeof d === 'string' ? [] : ix.map(i => (d.get(i) || {}).rev || 0)))) >= 1e5 ? 74 : 58;   // 100,000 이 왼쪽으로 잘렸다
  CMP_MET.filter(m => has(m.id)).forEach(m => {
    // 이 지표가 쓰는 줄 — 전사 지표면 회사 줄, 아니면 켠 줄(비중은 사업부·지역만)
    const src = m.tot ? cdata : data;
    const names = m.tot ? cos.map(c => cmpCoName(c.k)) : lines.map(l => cmpLineName(l.k, l.it));
    const colors = m.tot ? cos.map(c => c.col) : lines.map((l, j) => CMP_COLORS[j % CMP_COLORS.length]);
    const ok = j => typeof src[j] !== 'string' && (!m.part || lines[j].it !== 'tot');
    const at = (j, i) => ok(j) ? src[j].get(i) || null : null;
    const val = (i, j) => { const x = at(j, ix[i]); return x ? metV[m.id](x) : null; };
    if (!names.some((_, j) => ok(j) && labs.some((_, i) => val(i, j) != null))) {
      skipped.push(m.t + (m.part ? ' — 사업부·지역 줄을 켜야 나옵니다'
        : m.id === 'gpm' ? (GPQ_ST === 'loading' ? ' — 받는 중' : ' — GP 자료가 아직 없습니다') : ' — 값 없음'));
      return;
    }
    const pct = m.kind === 'pct', fmt = pct ? pcN : fmtN;
    let logOn = false;
    if (!pct && m.id === 'rev') {                              // 큰 회사와 작은 회사 차이가 5배 넘으면 로그 축(회원님 12/10). '축' 단추로 바꾼다
      const mx = names.map((_, j) => Math.max(0, ...labs.map((_, i) => val(i, j) || 0))).filter(v => v > 0);
      logOn = CS.ax === 'log' || (CS.ax !== 'lin' && mx.length > 1 && Math.max(...mx) / Math.min(...mx) > 5);
    }
    // 넷 넘게 켜면 숫자가 많다 — 그림을 조금 높이고, 칸까지 많으면 글씨를 줄여 숫자가 제 점 가까이 앉게(12/22). 축 자리(L)는 모든 그림이 같게.
    const opt = { log: logOn, vals: val, fmt, pct, H: 340 + 60 * Math.min(4, Math.max(0, lines.length - 3)), W: Math.max(1000, n * 34), L: axL, colors,
      fs: n <= 14 ? 20 : lines.length > 3 ? 16 : n < 30 ? 17 : 20,   // 30칸부터는 W 가 넓어져 화면에선 저절로 줄어 보인다
      ax: 16, sw: 3.4, fit: 1 };   // 화면 폭 1000 안 · 글씨 크고 진하게(12/9)   // 점마다 숫자를 다 적는다(회원님 12/9) — 칸이 많으면 그림을 넓혀 숫자 자리를 낸다
    // 로그 축 단추는 위 지표 줄에 — 제목 옆에 두면 그림을 캡처할 때 같이 찍힌다(회원님 12/22). 그림 안에는 단추를 두지 않는다.
    if (m.id === 'rev' && CS.m.includes('rev'))
      tabs.insertAdjacentHTML('afterbegin', '<button type="button" class="' + (logOn ? 'on' : '') + '" data-cmpax="' + (logOn ? 'lin' : 'log') +
        '" title="매출 그림을 로그 축으로 — 매출 차이가 큰 회사끼리도 선 모양(성장)이 같은 눈으로 보인다">로그 축</button>');
    let cell = CS.m.includes(m.id) ? '<div class="cmpcell"><div class="finhead sub">' + m.t + '</div>' + segLines(names, labs, ok, opt) + '</div>' : '';
    if (CS.m.includes(m.id + '_y')) {
      const yv = (i, j) => {
        const c = at(j, ix[i]), o = at(j, ix[i] - 4);
        if (c && c.yoS && m.id === 'rev') return c.yo;       // 회사가 기준을 바꾼 해 — 같은 기준끼리 견준 값(환율만 옮김)
        if (!c || !o) return null;
        for (let t = ix[i] - 3; t <= ix[i]; t++) if ((at(j, t) || {}).brk) return null;   // 그 사이에 이 줄이 다시 짜였으면 안 그린다
        const p = metV[m.id](c), q = metV[m.id](o);
        if (p == null || q == null) return null;
        return pct ? p - q : (q > 0 ? p / q - 1 : null);
      };
      cell += '<div class="cmpcell"><div class="finhead sub">' + m.t + (pct ? ' YoY(%p)' : ' YoY') + '</div>' +
        segLines(names, labs, ok, Object.assign({}, opt, { vals: yv, pct: true, log: false,
          fmt: pct ? (v => { const r = Math.round(v * 100) || 0; return (r > 0 ? '+' : '') + r + 'p'; }) : pcN })) + '</div>';
    }
    cells.push(cell);
  });
  let h = '<div class="cmpgrid">' + cells.join('') + '</div>';
  h += '<div class="finlegend">' + lines.map((l, j) => typeof data[j] === 'string' ? '' :
    '<span class="lg" style="--c:' + CMP_COLORS[j % CMP_COLORS.length] + '">' + esc(cmpLineName(l.k, l.it)) + '</span>').join('') + '</div>';
  if (skipped.length) h += '<p class="cmpnote">안 그린 지표: ' + esc(skipped.join(' · ')) + '</p>';
  if (bad.length) h += '<p class="cmpnote">못 그린 줄: ' + esc(bad.join(' · ')) + '</p>';
  out.innerHTML = cells.length ? '<div class="finwrap">' + h + '</div>' : '';
}

function cmpAddCo(k, it) {
  CMP_BAD.delete(k);
  let c = CS.cos.find(x => x.k === k);
  if (!c) { CS.cos.push(c = { k, on: [] }); if (CS.cos.length > 8) CS.cos.shift(); }
  if (it && !c.on.includes(it)) c.on.push(it);
  cmpDraw();
}

(function cmpInit() {
  const q = document.getElementById('cmpQ'), list = document.getElementById('cmpList');
  if (!q || !list) return;
  let hits = [];
  const draw = () => {
    hits = fqSearch(q.value).filter(x => D.fin && D.fin[x.k]);
    list.innerHTML = hits.length ? hits.map((x, i) => '<div class="fqi" data-i="' + i + '">' + FL(x.r[9]) +
      '<span class="fqn">' + esc(x.r[2]) + '</span><span class="fqc">' + esc(x.r[1]) +
      (x.r[7] && x.r[7] !== x.r[2] ? ' · ' + esc(x.r[7]) : '') + '</span></div>').join('')
      : (q.value.trim() ? '<div class="fqnone">실적이 실린 회사 중에 없습니다.</div>' : '');
    list.hidden = !q.value.trim();
  };
  const pick = k => { cmpAddCo(k, 'tot'); q.value = ''; list.hidden = true; };
  q.addEventListener('input', draw);
  q.addEventListener('keydown', e => { if (e.key === 'Enter' && hits[0]) { e.preventDefault(); pick(hits[0].k); } });
  list.addEventListener('mousedown', e => {
    const it = e.target.closest('.fqi'); if (!it) return;
    e.preventDefault(); pick(hits[+it.dataset.i].k);
  });
  q.addEventListener('blur', () => setTimeout(() => { list.hidden = true; }, 150));
  const sec = document.getElementById('cmpSec');
  [sec, document.getElementById('cmpTabs')].forEach(el => el.addEventListener('click', e => {
    const t = e.target.closest('button'); if (!t) return;
    if (t.dataset.cmpold) { const id = t.dataset.cmpold; cmpOldOpen.has(id) ? cmpOldOpen.delete(id) : cmpOldOpen.add(id); cmpDraw(); return; }
    if (t.dataset.ci != null && t.dataset.it) {                 // 줄 켜고 끄기 — 한 번 더 누르면 빠진다
      const c = CS.cos[+t.dataset.ci], it = t.dataset.it;
      if (!c) return;
      const n = c.on.indexOf(it);
      if (n >= 0) c.on.splice(n, 1);
      else if (CS.cos.reduce((s, x) => s + x.on.length, 0) < CMP_MAX_LINES) c.on.push(it);
      cmpDraw(); return;
    }
    if (t.dataset.cmpdel != null) { CS.cos.splice(+t.dataset.cmpdel, 1); cmpDraw(); return; }
    if (t.dataset.cmpclear) { CS.cos = []; CMP_HIST = []; CS.from = CS.to = ''; CS.full = 0; delete CS.ax; cmpDraw(); return; }
    if (t.dataset.cmphv) { CS.hv = +t.dataset.cmphv; cmpDraw(); return; }   // 반기로 맞춤 켜고 끄기
    if (t.dataset.cmpax) { CS.ax = t.dataset.cmpax; cmpDraw(); return; }   // 로그 축 켜고 끄기
    if (t.dataset.met) {
      const n = CS.m.indexOf(t.dataset.met);
      if (n >= 0) CS.m.splice(n, 1); else CS.m.push(t.dataset.met);
      cmpDraw(); return;
    }
  }));
  cmpDraw();
})();

function openHit(x) {
  if (!x) return;
  const r = x.r, m = r[9];
  if (!picked.has(m)) { picked = new Set([m]); refresh(); }
  const w = r[0] ? mondayOf(slotOf(r)) : '';       // 발표일 없는 회사는 달력을 옮기지 않는다
  const mv = w && D.weeks.includes(w) && w !== week ? () => { if (w !== week) go(w); } : null;
  fq.value = ''; fqClose(); fq.blur();
  openModal(x.k, r[0] ? slotOf(r) : '');
  if (!mv) return;
  if (MDP && MDP.k === x.k && MDP.it) MDP.end = mv; else mdIdle(mv);      // 뒤에 가린 달력은 창을 다 그린 뒤에 옮긴다
}

/* ── 폰 모드 — 돋보기 → 폰 크기 검색 → 폰 크기 상세창(회원님 11/28) ──────────
   손으로 확대해 검색하고 다시 줄여 실적을 보던 것을, 줄인 PC 화면 그대로 둔 채 바로 하게 한다.
   상세창 내용은 PC 와 같다(openModal 그대로). 크기만 보이는 화면 한 장에 맞춘다. */
const PH = (matchMedia('(pointer:coarse)').matches && Math.min(screen.width, screen.height) <= 820) || /[?&]ph=1/.test(location.search);
const phFindL = document.getElementById('phFindL'), phq = document.getElementById('phq'),
      phRes = document.getElementById('phRes');
let phHits = [], phWas = '';
function phFit() {
  const vv = window.visualViewport;
  const vw = vv ? vv.width : innerWidth, vh = vv ? vv.height : innerHeight;
  const sw = innerWidth > innerHeight ? Math.max(screen.width, screen.height) : Math.min(screen.width, screen.height);   // 지금 방향의 폰 폭
  const z = Math.max(1, vw / sw);
  // 값은 쓰는 칸에만, 달라졌을 때만 적는다(12/29) — 문서 뿌리에 적으면 뒤에 가린 달력까지 매번 다시 셈한다
  const v = { '--phz': z, '--phx': (vv ? vv.offsetLeft : 0) + 'px', '--phy': (vv ? vv.offsetTop : 0) + 'px',
    '--phvw': vw + 'px', '--phvh': vh + 'px', '--phw': (vw / z) + 'px', '--phh': (vh / z) + 'px' }, j = JSON.stringify(v);
  if (j === phWas) return;
  phWas = j;
  document.querySelectorAll('.phlayer, .phlayer > *, #mdBack, #mdBack .md').forEach(e => { for (const n in v) e.style.setProperty(n, v[n]); });
}
function phDraw() {
  const q = phq.value.trim();
  phHits = fqSearch(q);
  clearTimeout(fqHint); fqHint = setTimeout(() => phHits.slice(0, 3).forEach(x => coHint(x.k)), 200);
  phRes.innerHTML = !q ? '<div class="fqnone">회사 이름이나 코드를 넣으세요.</div>' : !phHits.length
    ? '<div class="fqnone">찾는 종목이 없습니다.</div>'
    : phHits.map((x, i) => {
        const r = x.r, dd = Math.round((parse(r[0]) - parse(D.today)) / 86400000);
        return '<div class="fqi" data-i="' + i + '">' + FL(r[9]) +
          '<span class="fqn">' + esc(r[2]) + '</span>' +
          '<span class="fqc">' + esc(r[1]) + (r[7] && r[7] !== r[2] ? ' · ' + esc(r[7]) : '') + '</span>' +
          '<span class="fqd">' + (!r[0] ? '발표일 미정' : r[0] + (dd === 0 ? ' · 오늘' : dd > 0 ? ' · D-' + dd : ' · ' + (-dd) + '일 전')) + '</span></div>';
      }).join('');
}
function phOpenSet() {     // 폰 층(검색·상세창)이 하나라도 열려 있으면 화면 전체의 사파리 글자 자동 키우기를 끈다
  const open = !phFindL.hidden || !document.getElementById('mdBack').hidden;
  document.documentElement.classList.toggle('phopen', PH && open);
}
function phOpenFind() { phFit(); phFindL.hidden = false; phOpenSet(); phq.value = ''; phDraw(); phq.focus(); }
function phCloseFind() { phFindL.hidden = true; phOpenSet(); phq.blur(); }
/* 표(연간 표 등)가 폰 폭보다 넓으면 표째로 줄여 한눈에 — 옆으로 밀지 않게. 그래프는 CSS 가 폭에 맞춘다. */
const PH_TXT = 1.5;      // 폰에서 그래프 안 글씨 배율(회원님 11/28 "글자 크기만 더 키울 수 있나")
function phFitWide(roots) {
  // 재는 일끼리, 고치는 일끼리 몬다(12/29) — 번갈아 하면 글자마다 창을 다시 앉혔다
  const all = q => roots.flatMap(r => r.nodeType !== 1 ? [] : (r.matches(q) ? [r] : []).concat([...r.querySelectorAll(q)]));
  // 폰은 그래프를 폭에 맞춰 줄이므로 글씨가 깨알 — 글자마다 1.5배(원래 크기 차이는 그대로). 한 번만.
  const tx = all('svg text:not([data-ph])'), fs = tx.map(t => parseFloat(getComputedStyle(t).fontSize) || 12);
  tx.forEach((t, i) => { t.style.fontSize = (fs[i] * PH_TXT).toFixed(1) + 'px'; t.dataset.ph = '1'; });
  // 글씨를 키우면 세워 쓴 분기 이름(4Q26E 등)이 그림 아래로 넘쳐 잘린다(회원님 12/11) — 글씨가 다 들어가게 그림 높이를 늘린다
  const fc = all('.fcwrap').map(b => [b, b.firstElementChild]).filter(x => x[1]);
  fc.forEach(x => { if (x[1].style.zoom) x[1].style.zoom = ''; });
  const sv = all('svg').map(s => { const vb = s.viewBox && s.viewBox.baseVal; if (!vb || !vb.height) return 0;
    try { const b = s.getBBox(), bot = b.y + b.height + 4; return b.height && bot > vb.y + vb.height && [s, [vb.x, vb.y, vb.width, (bot - vb.y).toFixed(1)].join(' ')]; } catch (e) { return 0; } });
  const zm = fc.map(([b, t]) => { const need = t.scrollWidth, have = b.parentElement.clientWidth; return need > have && have > 0 && (have / need).toFixed(3); });
  sv.forEach(x => x && x[0].setAttribute('viewBox', x[1]));
  zm.forEach((z, i) => { if (z) fc[i][1].style.zoom = z; });      // transform 은 사파리에서 흐려진다 — zoom
  roots.forEach(r => { r.phOk = 1; });                             // 아래 감시가 방금 맞춘 것을 또 재지 않게
}
if (PH) {
  document.body.classList.add('ph');
  phFit();
  if (window.visualViewport) {
    visualViewport.addEventListener('resize', phFit);
    visualViewport.addEventListener('scroll', phFit);
  }
  addEventListener('orientationchange', () => setTimeout(phFit, 300));
  document.getElementById('phFab').onclick = phOpenFind;
  document.getElementById('phqX').onclick = phCloseFind;
  document.getElementById('mdX').onclick = () => closeModal();
  phq.oninput = phDraw;
  phq.onkeydown = e => { if (e.key === 'Enter' && phHits.length) { e.preventDefault(); openHit(phHits[0]); phCloseFind(); } };
  phRes.onclick = e => {
    const it = e.target.closest('.fqi');
    if (it) { openHit(phHits[Number(it.dataset.i)]); phCloseFind(); }      // 창을 먼저 — 글자 자동 키우기를 껐다 켰다 하면 달력까지 다시 앉힌다
  };
  const mdFin = document.getElementById('mdFin');
  // 창 안이 바뀌면(범례·주가 그림·가이던스) 바뀐 곳만 맞춘다
  let phT = 0, phR = new Set();
  new MutationObserver(ms => {
    for (const m of ms) { const s = m.target.closest('svg'); if (s) phR.add(s); else m.addedNodes.forEach(n => { if (n.nodeType === 1) phR.add(n); }); }
    if (!phR.size) return;
    cancelAnimationFrame(phT);
    phT = requestAnimationFrame(() => { const r = [...phR].filter(n => mdFin.contains(n) && (!n.phOk || n.tagName === 'svg')); phR = new Set(); if (r.length) phFitWide(r); });
  }).observe(mdFin, { childList: true, subtree: true });
  // 글꼴이 늦게 오면 글자 폭이 달라진다 — 열린 창을 다시 맞춘다
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', () => { if (!document.getElementById('mdBack').hidden) phFitWide([...mdFin.children]); });
  new MutationObserver(() => { phOpenSet(); if (!document.getElementById('mdBack').hidden) phFit(); })
    .observe(document.getElementById('mdBack'), { attributes: true, attributeFilter: ['hidden'] });
}

let fqHint = 0;
fq.oninput = () => {
  fqHits = fqSearch(fq.value); fqAt = fqHits.length ? 0 : -1; fqDraw();
  clearTimeout(fqHint); fqHint = setTimeout(() => { if (fqHits[0]) coHint(fqHits[0].k); }, 250);      // 맨 위 회사 자료를 미리
};
/* 회사 칸에 마우스를 올리거나 손가락이 닿으면 그 회사 자료를 미리 받는다 — 누르는 순간 바로 뜨게(12/24) */
if (LZ) {
  const at = e => { const t = e.target.closest && e.target.closest('[data-key], [data-mcode]'), k = t && (t.dataset.key || 'jp:' + t.dataset.mcode); return k && MKT[k.split(':')[0]] ? k : ''; };
  let wait = 0;
  document.addEventListener('pointerover', e => { clearTimeout(wait); const k = at(e); if (k && e.pointerType !== 'touch') wait = setTimeout(coHint, 90, k); }, { passive: true });
  document.addEventListener('pointerdown', e => coHint(at(e)), { passive: true });
}
fq.onfocus = () => { if (fq.value.trim()) { fqHits = fqSearch(fq.value); fqDraw(); } };
fq.onkeydown = e => {
  if (e.key === 'Escape') { fq.value = ''; fqClose(); fq.blur(); return; }
  if (!fqHits.length) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    fqAt = (fqAt + (e.key === 'ArrowDown' ? 1 : fqHits.length - 1)) % fqHits.length;
    fqDraw();
  } else if (e.key === 'Enter') {
    e.preventDefault();
    fqOpen(fqAt < 0 ? 0 : fqAt);
  }
};
fqList.onmousedown = e => {          // click 이면 blur 가 먼저 와서 목록이 닫힌다
  const it = e.target.closest('.fqi');
  if (it) { e.preventDefault(); fqOpen(Number(it.dataset.i)); }
};
document.addEventListener('click', e => {
  if (!e.target.closest('.find')) fqClose();
});
/* 어디서든 '/' 를 누르면 검색칸으로 간다. 글자를 치던 중이면 그대로 둔다. */
document.addEventListener('keydown', e => {
  if (e.key === '/' && !/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) {
    e.preventDefault(); fq.focus(); fq.select();
  }
});

/* ── 방금 발표 피드 ─────────────────────────────────────────── */
const FEED_HOURS = 72, FEED_MAX = 3000;   // 80건으로 자르니 일본 15시 몰림 한 번에 24시간도 못 봤다(회원님 10/30) — 72시간 전부
const KIND_SHORT = { '第１': '1Q', '第２': '2Q', '第３': '3Q', '本': '본결산' };
const capWon = b => { const w = b * 1e9 * D.usdKrw;
  return w >= 1e12 ? (w / 1e12).toFixed(1) + '조' : Math.round(w / 1e8).toLocaleString() + '억'; };
function renderFeed() {
  const list = document.getElementById('fdList');
  if (!list) return;
  const now = Date.now(), seen = new Map();
  for (const r of ROWS) {
    if (r[14] !== 1 || !r[12] || !r[13]) continue;
    const t = Date.parse(r[12] + 'T' + r[13] + ':00+09:00');
    if (!(t <= now + 5 * 60e3) || now - t > FEED_HOURS * 3600e3) continue;
    const k = keyOf(r), o = seen.get(k);
    if (!o || o.t < t) seen.set(k, { r, t });
  }
  const items = [...seen.values()].sort((a, b) => b.t - a.t || (b.r[11] || 0) - (a.r[11] || 0)).slice(0, FEED_MAX);
  const hr = items.filter(x => now - x.t < 3600e3).length;
  document.getElementById('fdMeta').textContent =
    items.length ? (hr ? '1시간 내 ' + hr + '건 · ' : '') + '최근 ' + FEED_HOURS + '시간 ' + items.length + '건' : '';
  document.getElementById('fdMeta').classList.toggle('can', items.length > 5);
  if (!items.length) { list.innerHTML = '<div class="fdnone">최근 ' + FEED_HOURS + '시간 안에 들어온 발표가 없습니다.</div>'; return; }
  const ago = t => {
    const m = Math.floor((now - t) / 60e3);
    return m < 1 ? '방금' : m < 60 ? m + '분 전' : m < 1440 ? Math.floor(m / 60) + '시간 전'
         : Math.floor(m / 1440) + '일 전';
  };
  list.innerHTML = items.map(({ r, t }) => {
    const m = r[9], isNew = now - t < 3600e3;
    const kind = KIND_SHORT[r[4]] || r[4] || '';
    const sub = ['<span class="fc">' + esc(r[1]) + '</span>', esc(kind),
                 r[11] ? capWon(r[11]): '']
                .filter(Boolean).join(' · ');
    const day = r[12].slice(5).replace('-', '/');
    return '<div class="fd m-' + m + (isNew ? ' new' : '') + '" data-key="' + esc(keyOf(r)) +
      '" data-date="' + esc(r[0]) + '" title="' + esc(MKT[m] ? MKT[m].ko : m) + ' · 한국 ' + day + ' ' + r[13] + '">' +
      '<div class="fn">' + FL(m) + ' ' + esc(r[2]) + '</div><div class="ft">' + r[13] + '</div>' +
      '<div class="fs">' + sub + '</div><div class="fa">' + (isNew ? '<span class="fdnew">NEW</span>' : '') + esc(ago(t)) + '</div></div>';
  }).join('');
}
setInterval(renderFeed, 60e3);
/* 새 빌드가 올라오면 화면을 새로 받는다 — 상세창이 열렸거나 입력 중이면 미룬다.
   빌드는 2~3분마다라 그때마다 36MB 를 다시 받으며 보던 화면이 깜빡였다(회원님 11/28 "계속 새로고침된다").
   새 실적은 실시간 서버가 새로고침 없이 넣어 준다(rtApply). 그래서 보고 있는 중이면 30분에 한 번까지만, 5분 손을 안 댔을 때만.
   다른 탭에 가 있으면(document.hidden) 그때 받는다 — 돌아오면 새 판이다. */
const ES_LOADED = Date.now();
let esTouched = Date.now();
['pointerdown', 'keydown', 'wheel', 'touchstart', 'scroll'].forEach(e => addEventListener(e, () => { esTouched = Date.now(); }, { passive: true }));
setInterval(() => {
  if (!document.getElementById('mdBack').hidden) return;
  const phF = document.getElementById('phFindL');
  if (phF && !phF.hidden) return;
  const a = document.activeElement;
  if (a && /INPUT|SELECT|TEXTAREA/.test(a.tagName)) return;
  if (!document.hidden && (Date.now() - ES_LOADED < 30 * 60e3 || Date.now() - esTouched < 5 * 60e3)) return;
  fetch('./version.txt?t=' + Date.now(), { cache: 'no-store' })
    .then(r => r.ok ? r.text() : '')
    .then(v => {
      v = (v || '').trim();
      if (!v || v === ES_BUILD) return;
      const u = new URL(location.href);
      if (u.searchParams.get('_v') === v) return;       // 이미 그 판을 달라고 했는데 아직 안 왔다 — 되풀이하지 않는다
      u.searchParams.set('_v', v);
      u.hash = '';
      try { sessionStorage.setItem('esY', String(Math.round(scrollY))); } catch (_) {}   // 보던 자리로 돌아온다
      esStash();                                            // 보던 비교·기간도 그대로
      location.replace(u.toString());
    }).catch(() => {});
}, 120e3);

/* ── 실시간 서버(Railway) ─────────────────────────────────────────
   공시가 뜨면 몇 초 안에 서버가 숫자를 뽑아 여기로 민다(SSE). 페이지를 다시 만들어
   배포하는 걸 기다리지 않는다 — 캘린더 줄·「방금 발표」·실적 차트에 바로 얹는다.
   다음 빌드가 같은 값을 정식으로 실어 오면 그쪽이 이긴다(빌드가 새로 그린다). */
const RT = D.rt || '';
/* 방금 발표한 실적의 사업부별 매출 — 실시간 서버가 공시 원문 표를 AI 로 읽어 보낸 것.
   사이트 다시 빌드(부문 막대)보다 몇 분 앞서 보인다. 회사 자료 그대로의 기준(분기/누계)과 단위를 적는다. */
const RTSEG = {};
function rtSegBlock(key) {
  let s = RTSEG[key];
  const N = !s && D.segNow && D.segNow[key];
  if (N) {
    const div = N.cur === 'JPY' ? 1e8 : 1e6;
    s = { segs: (N.names || []).map((n, i) => ({ n, v: N.vals[i] == null ? null : Math.round(N.vals[i] / div * 10) / 10,
                                                 y: N.y ? N.y[i] : null })),
          unit: N.cur === 'JPY' ? '억 엔' : '백만 ' + (N.cur || 'USD'), basis: N.label, src: '실적 보도자료·IR 자료' };
  }
  if (!s || !(s.segs || []).length) return '';
  const pf = v => Math.abs(v) >= 10 ? Math.round(v).toLocaleString() : v.toFixed(1);   // 두 자리 넘으면 소수점 없이(회원님 11/03)
  const pc = v => v == null || !isFinite(v) ? '—' : (v > 0 ? '+' : '') + (+v).toFixed(1) + '%';
  return '<div class="rtseg"><table><thead><tr><th style="text-align:left">방금 발표 · 사업부별 매출' +
    (s.basis ? ' (' + esc(s.basis) + ')' : '') + '</th><th>' + esc(s.unit || '') + '</th><th>전년비</th></tr></thead><tbody>' +
    s.segs.map(x => '<tr><th>' + esc(x.n) + '</th><td>' + (x.v == null ? '—' : (+x.v).toLocaleString()) +
      '</td><td class="' + (x.y > 0 ? 'up' : x.y < 0 ? 'dn' : '') + '">' + pc(x.y) + '</td></tr>').join('') +
    '</tbody></table><div class="rtnote">회사 공시 원문의 표를 AI 가 읽은 값 · ' + esc(s.src || '') + '</div></div>';
}
function rtApply(ev) {
  const m = ev.mkt, code = ev.code, key = m + ':' + code;
  if (!MKT[m]) return false;
  if (OUTSET.has(key)) return false;                      // 빌드가 뺀 회사(은행·리츠·부동산·ETF)는 실시간으로도 싣지 않는다
  // 예상(가이던스) 수정 공시는 실적 발표가 아니다 — 새 예상만 얹고 달력은 안 건드린다. 12/21 조지루시는 이 공시로 12/25 결산 줄이
  // 12/21 로 옮겨져 '발표 완료 ✓'가 붙었고, 분기 발표가 끝난 회사들은 없던 발표 줄이 새로 생겼다(12/24).
  // 분기 숫자도 안 얹는다: 예전 서버는 새 연간 예상에서 앞 세 분기를 빼 발표하지 않은 4Q 막대를 세웠다.
  if (ev.preInfo && ev.preInfo.what === '가이던스 수정') { ev = Object.assign({}, ev, { point: null }); if (coReady(key)) rtCo(ev); else RTC.push(ev); return true; }
  let r = ROWS.find(x => keyOf(x) === key && Math.abs(Date.parse(x[0]) - Date.parse(ev.date)) <= 4 * 864e5);
  // 장후 발표 회사의 서류가 다음 날 아침 접수되면(외국 기업 6-K — 그랩) 발표일을 옮기지 않는다
  const lateFile = r && r[10] === '장후' && (Date.parse(ev.date) - Date.parse(r[0])) === 864e5;
  // 뉴스(야후·와이어) 기사는 발표 전 예고·분석 기사가 섞인다 — 11/18 엔비디아가 월·화·수 세 칸에 떴다.
  // 예정일보다 이르거나, 장후 회사인데 그날 장 마감(15:55 ET) 전 기사면 발표가 아니다. 이미 실제 시각(8-K)으로 굳은 줄도 안 옮긴다.
  const news = /뉴스/.test(ev.src || '');
  if (r && news && (r[14] === 1 || ev.date < r[0] || (ev.date === r[0] && r[10] === '장후' && (ev.time || '') < '15:55'))) return false;
  // 캘린더 예정일(±4일)에 없는 공시·기사는 **새 분기 숫자가 있을 때만** 발표로 싣는다(회원님 12/17: "앱러빈 오늘 실적발표 아니잖아").
  // 12/16 앱러빈은 6주 지난 3분기 기사, 스틸다이내믹스는 분기 중간 가이던스 — 둘 다 이미 가진 3Q26 숫자였는데 새 줄(✓)을 만들었다.
  if (!r) {
    const lab = ev.point && ev.point[0], F = D.fin[key] || {};
    if (lab && D.fin[key] && !coReady(key) && F.lab !== lab && !(qkey(F.lab) && qkey(lab) > qkey(F.lab))) {   // 마지막 분기보다 옛 분기 — 가졌는지는 자료를 받아 봐야 안다
      coNeed(key).then(() => rtTake([ev], key), () => {});
      return false;
    }
    const have = lab && (F.lab === lab || (F.points || []).some(p => p[0] === lab && p[1] != null));
    if (have || /이미 발표된 분기|실적 아님/.test(ev.tgWhy || '') || (m === 'us' && !lab)) return false;
  }
  if (r && lateFile) {}                                   // 다음 날 아침 서류 — 날짜도 안 옮기고 줄도 새로 만들지 않는다
  else if (r) { r[0] = ev.date; r[12] = ev.kstDate; r[13] = ev.kstTime; r[14] = 1; }
  else {
    // 은행·리츠·ETF·채권 펀드는 싣지 않는다(빌드의 drop_banks_reits 와 같은 뜻 — 회원님 11/03 「493A 국채 ETF 는 왜 있나」)
    const raw = (ev.orig || '') + ' ' + (ev.name || '');
    if (m === 'jp' && /銀行|銀$|投資法人|ＥＴＦ|ＥＴＮ|国債|社債|債券|リート|ＲＥＩＴ|^Ｏｎｅ|^上場|^ｉ[ＳＦ]|^ＧＸ|^ＮＦ|^ＭＸ|ブル$|ベア$/.test((ev.orig || ev.name || '').trim())) return false;
    if (/\bREIT\b|\bETF\b|리츠|은행/.test(raw)) return false;
    // 이름은 우리가 이미 가진 같은 회사 줄의 한글 이름을 쓴다(실시간 서버는 TDnet 원문 이름을 보낸다)
    const known = rowOfKey(key);
    // 사이트에 없던 회사는 시총이 하한(미국·일본 500억 · 홍콩 1,000억 원) 이상이라고 확인될 때만 싣는다 — 모르면 안 싣는다(회원님 12/11)
    if (!known) {
      const lo = { us: 5e10, jp: 5e10, hk: 1e11 }[m], cap = +ev.cap || 0;
      if (lo && (!cap || cap * 1e9 * (D.usdKrw || 1400) < lo)) return false;
    }
    r = [ev.date, code, known ? known[2] : (ev.name || code), ev.fy || '', ev.kind || '', ev.sector || (known ? known[5] : ''), '',
         ev.orig || ev.name || code, known ? known[8] : 2, m, '', ev.cap || (known ? known[11] : 0), ev.kstDate, ev.kstTime, 1];
    ROWS.push(r);
  }
  if (m === 'us') { D.live = D.live || {}; D.live[code] = [ev.date, ev.url || '']; }
  if (ev.brief && (ev.brief.segs || []).length) RTSEG[key] = Object.assign({ src: ev.src }, ev.brief);
  if (coReady(key)) rtCo(ev); else RTC.push(ev);          // 회사 자료를 아직 안 받았으면 받을 때 얹는다(coNeed)
  return true;
}
const RTC = [];
// 서버가 준 사업부 합이 그 분기 매출보다 터무니없이 크면 누계가 석 달 칸에 앉은 것이다(시마무라 12/24 — 아홉 달 누계라 매출의 2.9배) — 안 얹는다.
// 부문끼리 주고받은 매출까지 싣는 회사가 있어, 그 회사 평소 비율(합 ÷ 매출, 최근 여섯 분기의 가운데 값)의 1.5배를 넘을 때만.
function rtSegOver(key, sp, pt) {
  if (!pt || pt[0] !== sp.label || !(pt[1] > 0)) return false;
  const sum = a => a.reduce((t, v) => t + (v > 0 ? v : 0), 0), fin = ((D.fin[key] || {}).points) || [];
  const past = ((D.seg[key] || {}).pts || []).filter(p => p[0] !== sp.label).slice(-6).map(p => {
    const q = fin.find(x => x[0] === p[0]);
    return q && q[1] > 0 ? sum(p.slice(1)) / q[1] : 0;
  }).filter(x => x > 0).sort((x, y) => x - y);
  return sum(sp.vals || []) > pt[1] * 1.5 * Math.max(1, past.length ? past[past.length >> 1] : 1);
}
function rtCo(ev) {                                       // 실적 차트·사업부·회사 예상에 얹기
  const m = ev.mkt, key = m + ':' + ev.code;
  if (ev.finAll && !(D.fin[key] && (D.fin[key].points || []).length >= 2)) D.fin[key] = ev.finAll;
  // 보도자료 부문 표(AI 판독) — 사업부별 막대에 이번 분기를 곧바로 얹는다.
  const sp = ev.segPoint;
  if (sp && sp.label && !rtSegOver(key, sp, ev.point)) {
    const sg = D.seg[key], v = {};
    (sp.names || []).forEach((n, i) => { v[n] = sp.vals[i]; });
    if (sg && !sg.pts.some(p => p[0] === sp.label)) sg.pts.push([sp.label].concat(sg.names.map(n => v[n] == null ? null : v[n])));
    else if (!sg) D.seg[key] = { names: sp.names, pts: [[sp.label].concat(sp.vals)] };
  }
  // 일본 회사 통기 예상(가이던스) — 연간 표의 당해 칸·브리핑이 곧바로 새 예상을 쓴다.
  if (m === 'jp' && ev.guide && ev.guide.end && ev.guide.now) {
    const o = D.fcst[key] || {}, now = ev.guide.now, same = (o.end || '').slice(0, 7) === ev.guide.end.slice(0, 7);      // (AI 가 읽은 것은 날이 28일로 온다) 결산기가 넘어갔으면 '직전 예상'은 지난해 것이라 견주지 않는다
    const ni = now[2] == null ? null : now[2];
    D.fcst[key] = Object.assign({}, o, { end: ev.guide.end, rev: now[0], opi: now[1], ts: ev.date, ni: ev.preInfo ? ni : same ? o.ni : null,
      prevRev: !same ? null : o.rev !== now[0] ? o.rev : o.prevRev,
      prevOpi: !same ? null : o.opi !== now[1] ? o.opi : o.prevOpi });
    // 수정 공시: 연간 표의 당해 칸이 회사의 **옛 예상**이면(컨센서스가 아니면) 새 예상으로 바꾼다 — 알림 글과 그림이 다른 숫자를 말했다(12/24)
    const b = ev.preInfo && same && (((D.ann || {})[key] || {}).y || []).find(r => r[5] && r[0].slice(0, 7) === ev.guide.end.slice(0, 7));
    if (b) [o.rev, o.opi, o.ni].forEach((v, i) => { if (v != null && b[i + 1] === v) b[i + 1] = i === 2 ? ni : now[i]; });
  }
  if (ev.point && ev.point[1] != null) {
    const f = D.fin[key] = D.fin[key] || { freq: 'Q', cur: ev.cur, points: [] };
    const pt = [ev.point[0], ev.point[1], ev.point[2]];
    // 이미 가진 다른 분기와 매출·영업이익이 똑같으면 같은 분기를 다음 분기로 잘못 붙인 것이다 — 싣지 않는다(11/04 재팬아이웨어 3Q26=2Q26)
    const same = (f.points || []).some(p => p[0] !== pt[0] && p[1] && pt[1] && Math.abs(p[1] - pt[1]) <= Math.abs(p[1]) * 0.001 &&
      (pt[2] == null || (p[2] != null && Math.abs(p[2] - pt[2]) <= Math.abs(p[2]) * 0.001 + 1)));
    const i = (f.points || []).findIndex(p => p[0] === pt[0]);
    if (same) {} else if (i >= 0) f.points[i] = pt; else (f.points = f.points || []).push(pt);
  }
}
function rtRepaint(key) {
  reslice(); renderAll();
  if (key && mdKey === key) {
    const r = ROWS.find(x => keyOf(x) === key);
    if (r) openModal(key, r[0]);
  }
}
let RTQ = [];                                 // 자료가 다 오기 전에 온 실시간 실적 — esFull 이 넣는다
function rtTake(evs, key) {
  if (!D_FULL) { RTQ.push(...evs); return; }
  let n = 0;
  for (const e of evs) { try { n += rtApply(e) ? 1 : 0; } catch (_) {} }
  if (n) rtRepaint(key);
}
if (RT) {
  fetch(RT + '/api/live', { cache: 'no-store' }).then(r => r.json()).then(j => {
    rtTake(j.events || []);
  }).catch(() => {});
  /* 서버가 끊기면(1/2 회원님 「고장 대비」): 화면의 숫자는 그대로 두고, 25초 넘게 안 붙을 때만 아래에 한 줄. 다시 붙으면 그동안 온 것을 받고 지운다.
     잠깐 끊김(배포·와이파이 바뀜)은 브라우저가 스스로 다시 붙으므로 알리지 않는다. */
  let down = 0, told = false, es = null;
  const tell = on => {
    if (on === told) return;
    told = on;
    let d = document.getElementById('rtDown');
    if (!d) { d = document.createElement('div'); d.id = 'rtDown'; d.setAttribute('role', 'status'); d.textContent = '실시간 연결 끊김 · 마지막으로 받은 숫자 표시 중'; document.body.append(d); }
    const vv = window.visualViewport;
    d.style.zoom = PH && vv ? Math.max(1, vv.width / Math.min(screen.width, screen.height)) : 1;
    d.classList.toggle('on', on);
  };
  const join = () => {
    try {
      es = new EventSource(RT + '/stream');
      es.onopen = () => {
        down = 0;
        if (told) fetch(RT + '/api/live', { cache: 'no-store' }).then(r => r.json()).then(j => rtTake(j.events || [])).catch(() => {});
        tell(false);
      };
      es.onerror = () => { down = down || Date.now(); };
      es.onmessage = m => { try { const e = JSON.parse(m.data); rtTake([e], e.key); } catch (_) {} };
    } catch (_) {}
  };
  join();
  if (!navigator.webdriver || /[?&]mo=1/.test(location.search)) setInterval(() => {
    if (!down || document.hidden) return;
    if (Date.now() - down > 25000) tell(true);
    if (es && es.readyState === 2) join();      // 브라우저가 포기한 연결은 우리가 다시 건다
  }, 15000);
}

/* 주·나라를 바꾸거나 회사를 찾을 때마다 부른다. 캘린더만 바로 그리고 아래쪽은 그다음에 — 월매출 표는 주·나라와
   상관없는데 매번 같이 그려서 검색 한 번에 0.5초씩 멈췄다(12/24). 월매출은 esFull 과 그 표의 단추에서만 그린다. */
let esLow = 0;
function renderAll() {
  renderFeed();
  renderTabs(); renderCards(); renderCapNote();
  renderCal(); renderBars();                       // 일자별 막대는 캘린더 바로 밑이라 같이 뜬다
  clearTimeout(esLow);
  if (D_FULL) esLow = setTimeout(renderLow, 80);
}
function renderLow() { renderGroups(); renderTable(); }
/* 상세창 자료까지 다 왔다 — 아래쪽 칸을 채우고, 기다리던 것(열어 둔 창·실시간 실적·메뉴 이동)을 마저 한다. */
let esNav = null;
function esFull(h) {
  Object.assign(D, h);
  D_FULL = true;
  if (D.monthlyNum !== MNUM) Object.assign(MNUM, D.monthlyNum || {});      // 가벼운 판은 월매출 숫자가 뒤에 온다
  mdGo();
  renderCal();
  renderMonthly(); bdDraw(); cmpDraw(); renderLow(); renderFoot();
  const q = RTQ; RTQ = [];
  if (q.length) rtTake(q);
  setTimeout(() => { try { document.fonts.load('400 16px "42dot Sans"', MD_CH); } catch (e) {} coAll(); }, 400);
  if (esNav && esNav.scrollIntoView) esNav.scrollIntoView({ block: 'start' });
  else if (esNav != null) scrollTo(0, +esNav);
  esNav = null;
}
reslice(); fillFilters(); fillWeeks(); renderFoot(); renderAll();
{ const c = new URLSearchParams(location.search).get('co'), r = c && rowOfKey(c); if (r) openModal(c, r[0]); }   // 주소에 ?co=jp:3360 → 그 회사 창을 바로 연다(점검용 · &ph=1 은 폰 모양)
/* 위 메뉴(시장 현황판·일본 월매출)는 주소에 「#…」 를 남기지 않고 내려간다(11/19 회원님: "들어가면 자꾸 일본 월차로 넘어간다").
   한 번 누른 「#mnMeta」 가 주소에 남아, 다시 들어오거나 2분마다 새 빌드를 받을 때마다 월매출로 뛰었다. */
document.querySelectorAll('.samurai-nav a[href^="#"]').forEach(a => a.addEventListener('click', e => {
  const t = document.getElementById(a.getAttribute('href').slice(1));
  if (!t) return;
  e.preventDefault();
  if (!D_FULL) esNav = t;                     // 위쪽 칸이 채워지며 자리가 밀린다 — 다 온 뒤 한 번 더
  t.scrollIntoView({ behavior: 'smooth', block: 'start' });
}));
(() => {
  const NAV = ['#bdMeta', '#mnMeta'];
  let y = null;
  try { y = sessionStorage.getItem('esY'); sessionStorage.removeItem('esY'); } catch (_) {}
  if (NAV.includes(location.hash)) {
    history.replaceState(null, '', location.pathname + location.search);
    if (y == null) scrollTo(0, 0);
  }
  if (y != null) esNav = +y;                  // 아래쪽이 다 채워진 뒤에 보던 자리로(esFull)
})();
try {
__MOTION__
} catch (e) { setTimeout(() => { throw e; }); }      // 움직임이 틀려도 화면은 그대로 돈다
</script>
<script>
/* ── 빨리 열기(12/24 회원님 "사이트 켤 때 느려진 거 같다") — 까닭은 docs/notes/screen.md 「빨리 열기」 ──
   payload 차례가 「캘린더·검색에 쓰는 것 → "split":1 → 나머지」다. 앞부분이 도착하면 바로 화면을 띄우고(esStart),
   나머지는 다 온 뒤에 채운다(esRest → 화면 코드의 esFull). 회사별 자료는 누를 때 따로 받는다(화면 코드의 coNeed). */
var ES_D = null, ES_TXT = '', ES_AT = -1;
/* 캘린더 줄 풀기 — 회사 이름·업종은 회사 표(co)에 한 번만 있다(lite_page.pack_rows) */
function esRows(z) {
  const w = z.r.length, own = [], col = [];
  z.r.forEach((c, j) => { if (c) { own.push(j); col.push(c.u ? c.i.map(x => c.u[x]) : c); } });
  return z.ref.map((x, i) => {
    const r = new Array(w);
    for (let n = 0; n < own.length; n++) r[own[n]] = col[n][i];
    for (let n = 0; n < z.k.length; n++) r[z.k[n]] = z.co[n][x];
    return r;
  });
}
function esStart(end) {
  if (ES_D) return;
  const p = document.getElementById('payload');
  if (!p) return;
  const cut = ',"split":1,', t = p.textContent, i = t.indexOf(cut);
  if (i < 0 && !end) return;
  ES_AT = i < 0 ? -1 : i + cut.length;
  ES_D = JSON.parse(i < 0 ? t : t.slice(0, i) + '}');
  if (ES_D.rowz) ES_D.rows = esRows(ES_D.rowz);
  clearInterval(ES_TICK);
  const s = document.createElement('script');
  s.textContent = document.getElementById('app').textContent + '\n//# sourceURL=app.js';
  document.head.appendChild(s);
}
function esRest() {
  esStart(true);
  const p = document.getElementById('payload'), t = p.textContent;
  const go = () => { const h = ES_AT < 0 ? {} : JSON.parse('{' + t.slice(ES_AT)); p.textContent = ''; esFull(h); };
  // 서버가 그림 찍을 때 쓰는 작은 페이지(realtime/shot.py)는 그 자리에서 끝낸다. 사람이 보는 화면은 캘린더를 먼저 그린 뒤에.
  if (t.length < 5e6 && !ES_D.lz) go(); else setTimeout(go, 60);
}
var ES_TICK = setInterval(esStart, 40);
</script>
<script id="payload" type="application/json">__DATA__</script>
<script>esRest();</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
