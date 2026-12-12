# -*- coding: utf-8 -*-
"""일본 큰 회사의 **결산설명회 질의응답(質疑応答)** 자료를 회사 IR 페이지에서 찾는다.

회원님(12/11): "일본 회사들 컨콜 내용이 손에 안 잡힌다 — 설명회 Q&A 를 싹 정리해 달라. 200곳부터."
TDnet 에 질의응답을 올리는 회사는 설명회 자료의 0.3% 뿐이라, 알맹이는 **회사 제 IR 페이지**에 있다.
닌텐도만 봐도 파일 이름이 `251105_2.pdf` · `260204.pdf` · `261106_2.pdf` 로 제멋대로다 — 주소를 짐작하지 말고 **링크를 따라가 찾는다.**

하는 일
  1. 대상: 시총 큰 순 일본 회사 `QA_N`(200)곳 — 은행·리츠(`markets.excluded`)는 뺀다.
  2. 회사 홈페이지(야후 assetProfile · 월매출 수집기가 이미 알아 둔 것은 그대로) → IR 맨 위 → 설명회·자료실 쪽으로
     링크를 따라 몇 장만 본다. 링크 글이 「質疑応答 · Q&A · 主な質問」인 것을 모은다(「よくあるご質問」은 뺀다).
  3. 찾은 자료마다 날짜를 링크 둘레 글·주소에서 읽고, 실적 발표일에 맞춰 **달력 분기**(3Q26)를 붙인다.
     날짜를 못 읽으면 분기를 지어 붙이지 않는다 — 버린다.
  4. 한 번 찾은 페이지는 `sites` 에 적어 두고 다음부터 곧장 간다. 다 돌았는데 못 찾은 회사는 `miss` 에 적고
     열흘 동안 다시 안 판다(남의 서버다).

쓰는 파일: `data/qa_jp.json` (이 수집기 하나만 쓴다). 질의응답을 한글로 정리하는 건 `ai_qa_jp.py` 가 한다.

    python scrape_qa_jp.py               # 대상 전부(시간 예산 안에서)
    python scrape_qa_jp.py 7974 6758     # 몇 곳만 — 무엇을 보고 무엇을 찾았는지 찍는다
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import markets
import monir
import scrape_mon_ir as mi

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "qa_jp.json"
MON_IR = HERE / "data" / "monthly_ir_jp.json"
VER = 1
QA_N = int(os.environ.get("QA_N", "100000"))   # 12/12 회원님 "시총 작은 회사까지 다" — 전체(시총 큰 순으로 차례가 온다)
# 시총 200 다음 차례로 먼저 보는 회사 — 소비재·게임·시계·인터넷·AI/반도체 핵심(12/12 회원님 "반다이남코·시계회사·리크루트 같은 데 다").
# 은행·리츠 거르기는 그대로 탄다. 실적 일정(earnings.json)에 없는 코드는 그냥 지나간다.
SHARD = os.environ.get("QA_SHARD", "")             # "3/12" — 열둘이 나눠 돈다(12/12 회원님 "에이전트 스웜으로 개빠르게")


def _sh(x):
    import hashlib
    return hashlib.sha1(json.dumps(x, sort_keys=True).encode()).hexdigest()[:10]


def in_shard(code):
    """이 일꾼 몫인가. 회사 코드로 나눠서 여러 일꾼이 같은 회사를 겹쳐 보지 않는다."""
    if not SHARD:
        return True
    i, n = (int(x) for x in SHARD.split("/"))
    import zlib
    return zlib.crc32(code.encode()) % n == i


# 12/12 회원님 "일단 소비재·B2C(인터넷 플랫폼 포함, 리크루트 같은) — 시총 1조 원 이상만". 업종 칸만으로는 못 가른다
# (서비스·정보통신에 B2B SI 가 섞임) → 시총 1조 원(≈ 0.69 bn 달러) 넘는 회사를 손으로 골랐다. QA_B2C=1 이면 이 회사들만.
B2C = set("""
3635 9697 4661 2371 2413 4751 6098 4665 4680 4755 4681 2695 9722 9616
7780 8050 7762 4928 4452 4911 8113 4922 4927 4912 4919 4527 4967
6758 6752 6952 6753 6750
8218 9267 7419 2782 3092 9936 3191 7564 8173 8242 8252 8255 2730 2702 3563 7550 8153 8179 8214 9843 9956
3088 3097 417A 7616 141A 3099 3197 3397 9989 456A 9627 3046 3048 3222 9974 3086 3087 3349 7512 7516 8267
8273 9842 9948 3387 3543 7453 7581 8237 8233 8282 9831 7532
9766 2121 4816 9404 4689 4676 9434 2432 4385 3765 9409 9433 9605 9684 3659 9468 9418 9601 581A 9602 9432
7974 9401 9436 4686
7201 7203 7211 7261 7267 7269 7270 7272
2229 2579 2811 2914 2212 2267 2805 2875 2222 2281 2282 2296 2810 2897 2206 2269 2801 2201 2587 2802 2264
2270 2501 2503 2602 2871 2502 2531
7839 7806 7867 7951 8022 7906 7936 7956 7832 7976 7846 7984 3591
3186 2726 2659 9861 2670 3391 8194 7649 9983 2809 3382 3148 4666 2593 215A 4194 8227 3050 2685 3549 8276
7611 7630
""".split())
B2C_ONLY = os.environ.get("QA_B2C", "") == "1"

PRIORITY = """
7832 7974 9684 9697 9766 6460 3659 3635 3765 7867 9468 4816 9602 8136 5032 5253 9418 2121 2432 4751
8050 7762 6952 2780
6098 4689 4755 3092 2413 4385 3994 4478 9449 4384 3923 4443 4483 3697 6027 4776 4194 2371 3769 3064 9984 9434
8035 6857 6920 6146 7735 6723 6526 4062 6981 6762 6954 6861 6501 6701 6702 3778 5803 5801 6532 4307 9613 285A
6525 3436 4063 6323 6315 6871 7741 6503 4704 4684 4768
4911 4452 4922 4927 4919 4928 4912 4967 4917 8113 9983 7453 3088 3382 8267 7532 3141 9843 2267 2802 2801 2897
2875 2212 2502 2503 2587 2914 7936 7956 7951 7272 3086 8233 3099 3197 3563 7550 9861 2702 4661 2229 2269 7846
3349 7649 9989 3391 3038 2670 7581 2685 7564 2181
""".split()
SECS = int(os.environ.get("QA_SECS", "1500"))
MAX_PAGES = int(os.environ.get("QA_PAGES", "28"))      # 한 회사에서 보는 페이지 수 상한
MISS_DAYS = int(os.environ.get("QA_MISS_DAYS", "10"))
REVISIT_HOURS = float(os.environ.get("QA_REVISIT_HOURS", "20"))
KEEP_DAYS = 430                                         # 이보다 옛 자료는 안 적는다(4분기 + 여유)

QA_RE = re.compile(r"質疑応答|質疑|Ｑ\s*＆\s*Ａ|Q\s*&(?:amp;)?\s*A|Q＆A|ＱＡ|主な(?:ご)?質問|一問一答|質問と回答|"
                   r"書き起こし|書起こし|ログミー|トランスクリプト|transcript", re.I)
# 결산설명 자료(슬라이드) — 질의응답에 안 나온 발표 내용도 핵심에 넣으려고 같이 모은다(12/12 회원님 "홈피에 있는 것도 뒤져서").
# TDnet 에 안 올리는 회사(信越·東レ·キッコーマン 등)는 회사 IR 자료실에만 있다. ai_qa_jp 가 TDnet 것이 없을 때 쓴다.
PRES_LINK = re.compile(r"決算説明(?:会)?資料|説明会資料|決算説明会|決算プレゼン|プレゼンテーション資料|決算補足説明|"
                       r"説明資料|presentation", re.I)
FAQ_RE = re.compile(r"よくある|FAQ|ＦＡＱ|お問い?合わせ|個人投資家|株式に関する|株主様からの|"
                    r"株主総会|議決権|採用|サステナビリティ|ESG|人権", re.I)
NAV_TXT = re.compile(r"IR|投資家|株主|ライブラリ|資料|説明会|イベント|プレゼン|決算|業績|財務|"
                     r"presentation|library|event|briefing|results|financial|investor", re.I)
NAV_STRONG = re.compile(r"説明会|イベント|プレゼン|presentation|event|briefing|setsumei|ライブラリ|library|"
                        r"IR資料|決算資料|決算説明|質疑", re.I)
NAV_SKIP = re.compile(r"\.(?:pdf|jpe?g|png|gif|zip|xlsx?|docx?|pptx?|mp4|mp3|csv)(?:$|\?)|"
                      r"/(?:en|english|eng|zh|cn|kr)/|lang=en|sustainab|csr|esg|recruit|career|news/?20|"
                      r"/stock|/kabu|/agm|/shareholder_meeting|/governance|/products?/", re.I)
A2 = re.compile(r"""(?is)<a\b[^>]*?href\s*=\s*["']([^"'#]+)["'][^>]*>(.*?)</a>""")
EIR_JS = re.compile(r"""https?://[\w.-]*eir-parts\.net/[^"'\s]+?\.js""")
DATE_PATS = [
    re.compile(r"(20\d{2})\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})\s*日?"),
    re.compile(r"令和\s*(\d{1,2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"),
]
URL_YMD8 = re.compile(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])([0-2]\d|3[01])(?!\d)")
URL_YMD6 = re.compile(r"(?<!\d)(2\d)(0[1-9]|1[0-2])([0-2]\d|3[01])(?!\d)")


def _txt(s):
    return monir._txt(s or "")


def _d(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def dates_in(text):
    """글 속 날짜들(나온 차례). 令和는 서기로."""
    out = []
    for i, p in enumerate(DATE_PATS):
        for m in p.finditer(text or ""):
            y = int(m.group(1)) + (2018 if i == 1 else 0)
            x = _d(y, m.group(2), m.group(3))
            if x:
                out.append((m.start(), x))
    return [x for _, x in sorted(out)]


URL_Y_MD = re.compile(r"/(20\d{2})/(0[1-9]|1[0-2])/(0[1-9]|1[0-2])([0-3]\d)[a-z]?/")
WEBCAST = re.compile(r"webcast|動画|音声|Listen|視聴|配信|ライブ|ウェブキャスト|video|audio|irwebmeeting|/vod/|vimeo|youtu", re.I)
FY_YM_Q = re.compile(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])[_-]?Q([1-4])(?!\d)", re.I)
ENG = re.compile(r"英語|English|/en/|[_-]en[._/-]|[_-]E\.pdf|_E_|[_-]eng?\b", re.I)
EARN = re.compile(r"決算|四半期|[1-4]Q|Q[1-4]|中間|通期|earning|results|financial", re.I)
FY_JP = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月期\s*(?:の)?\s*(第\s*([1-4１-４])\s*四半期|中間|上期|上半期|通期|期末|決算)?")
FY_EN = re.compile(r"FY\s*'?(\d{2}|20\d{2})\s*[-_ ]?\s*(?:Q|第)\s*([1-4])|(?<![A-Za-z0-9])(20\d{2})[/_-]([1-4])Q(?![A-Za-z0-9])|"
                   r"(?<![A-Za-z0-9])([1-4])Q\s*(?:FY)?\s*'?(\d{2}|20\d{2})(?![0-9])", re.I)


def _qname(end):
    """분기 끝 날짜 → 달력 분기 이름(기간 한가운데 = 끝 − 45일)."""
    m = end - timedelta(days=45)
    return f"{(m.month - 1) // 3 + 1}Q{m.year % 100:02d}"


def _end_of(fy_y, fy_m, n):
    """회계연도 끝(fy_y 년 fy_m 월)의 n 분기가 끝나는 달의 말일."""
    k = fy_y * 12 + (fy_m - 1) - 3 * (4 - n)
    y, m = divmod(k, 12)
    nxt = date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1)
    return nxt - timedelta(days=1)


def period_q(text, fy_m, today=None):
    """「2027年3月期 第2四半期」·「FY27Q2」 같은 기간 표기 → 달력 분기. 못 읽으면 ''.
    FY 숫자는 끝나는 해로 읽는 것이 일본 관례다(2027年3月期 = FY2027). 그렇게 읽은 기간이 아직 안 끝났으면
    시작하는 해로 다시 읽는다(HOYA 의 FY26 = 2027年3月期). 둘 다 지난 기간이면 끝나는 해로 둔다."""
    today = today or date.today()
    t = unicodedata.normalize("NFKC", text or "")
    m = FY_JP.search(t)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        tag = m.group(3) or ""
        n = int(m.group(4)) if m.group(4) else (2 if re.search(r"中間|上", tag) else 4)
        end = _end_of(y, mo, n)
        return _qname(end) if end <= today else ""
    m = FY_YM_Q.search(t)                                   # Recruit_202703Q2 = 2027年3月期 第2四半期
    if m:
        end = _end_of(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return _qname(end) if end <= today else ""
    if not fy_m:
        return ""
    m = FY_EN.search(t)
    if not m:
        return ""
    if m.group(1):
        y, n = int(m.group(1)), int(m.group(2))
    elif m.group(3):
        y, n = int(m.group(3)), int(m.group(4))
    else:
        n, y = int(m.group(5)), int(m.group(6))
    y = y + 2000 if y < 100 else y
    for fy_y in (y, y + 1) if fy_m != 12 else (y,):
        end = _end_of(fy_y, fy_m, n)
        if end <= today:
            return _qname(end)
    return ""


def url_date(u):
    path = urllib.parse.urlparse(u).path
    m = URL_Y_MD.search(path)
    if m and m.group(2) == m.group(3):
        return _d(m.group(1), m.group(3), m.group(4))
    m = URL_YMD8.search(path)
    if m:
        return _d(*m.groups())
    m = URL_YMD6.search(path.rsplit("/", 1)[-1]) or URL_YMD6.search(path)
    if m:
        return _d(2000 + int(m.group(1)), m.group(2), m.group(3))
    return None


def cal_q(announce):
    """발표일 → 그 발표가 다루는 달력 분기. 분기 이름은 기간 한가운데로 가르므로(financials.md)
    발표일에서 90일을 빼면 한가운데 근처다 — 11/06 → 3Q26 · 02/03 → 4Q25 · 05/08 → 1Q26 · 08/06 → 2Q26."""
    m = announce - timedelta(days=90)
    return f"{(m.month - 1) // 3 + 1}Q{m.year % 100:02d}"


def _host_ok(u, roots):
    h = urllib.parse.urlparse(u).netloc.lower().split(":")[0]
    return any(h == r or h.endswith("." + r) for r in roots)


def _root(u):
    h = urllib.parse.urlparse(u).netloc.lower().split(":")[0]
    p = h.split(".")
    if len(p) >= 3 and p[-2] in ("co", "or", "ne", "ac", "go") and p[-1] == "jp":
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def links(page, base):
    """(주소, 링크 글, 둘레 글) — 둘레 글은 링크 앞 300자 + 링크 글. 표 한 줄에 날짜가 따로 있는 꼴을 잡는다."""
    out = []
    for m in A2.finditer(page or ""):
        href, lab = m.group(1).strip(), m.group(2)
        if href.lower().startswith(("javascript:", "mailto:", "tel:")):
            continue
        u = urllib.parse.urljoin(base, href)
        ctx = _txt(page[max(0, m.start() - 900):m.start()])[-300:] + " " + _txt(lab)
        out.append((u, _txt(lab), ctx))
    return out


def eir_links(page, base):
    """E-IR(eir-parts.net) 자료실은 JS 로 그린다 — 그 js 묶음에 제목·주소가 들어 있다."""
    out = []
    for js in sorted(set(EIR_JS.findall(page or "")))[:4]:
        body = mi.get(js)
        for m in re.finditer(r'"(?:title|name)"\s*:\s*"([^"]{2,200})"[^{}]*?"(?:link|url|href|pdf)"\s*:\s*"([^"]+)"', body):
            t = m.group(1).encode().decode("unicode_escape", "ignore") if "\\u" in m.group(1) else m.group(1)
            u = urllib.parse.urljoin(js, m.group(2).replace("\\/", "/"))
            dm = re.search(r'"(?:date|pubdate|publish_date|disclosed?_?date)"\s*:\s*"([^"]+)"', body[m.start():m.start() + 600])
            out.append((u, t, (dm.group(1) if dm else "") + " " + t))
    return out


def doc_date(u, lab, ctx, page_text=""):
    ds = dates_in(lab) or dates_in(ctx)
    if ds:
        return ds[-1]
    return url_date(u)


def crawl(code, home, start_pages, fy_m=3, log=print):
    """홈(또는 지난번에 찾은 페이지)에서 시작해 질의응답 자료를 찾는다 → (자료들, 자료가 걸린 페이지들, 본 페이지 수)."""
    roots = {_root(home)} | {_root(p) for p in start_pages}
    seen, found, hosts, bodies = set(), {}, [], set()
    queue = [(1000, 0, p) for p in start_pages]
    n = tries = 0
    while queue and n < MAX_PAGES and tries < MAX_PAGES * 3:
        queue.sort(key=lambda x: (-x[0], x[1]))
        score, depth, url = queue.pop(0)
        key = url.split("#")[0].rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        page = mi.get(url)
        tries += 1
        # 못 받았거나 이미 본 것과 똑같은 페이지(흔한 IR 자리 여럿이 한 곳으로 가는 경우)는 셈에 넣지 않는다 —
        # 12/11 닌텐도: 28쪽 중 8쪽이 같은 IR 첫 페이지였다.
        h = hash(page) if page else None
        if not page or h in bodies:
            continue
        bodies.add(h)
        n += 1
        log(f"    ↳ {score} {url[:110]}")
        ls = links(page, url) + eir_links(page, url)
        # 페이지 자체가 질의응답이면(본문에 Q/A 가 여러 번) 그 페이지가 자료다
        title = _txt((re.search(r"(?is)<title[^>]*>(.*?)</title>", page) or [None, ""])[1] if re.search(r"(?is)<title", page) else "")
        h1 = _txt((re.search(r"(?is)<h1[^>]*>(.*?)</h1>", page) or [None, ""])[1] if re.search(r"(?is)<h1", page) else "")
        if QA_RE.search(title + " " + h1) and not FAQ_RE.search(title + " " + h1):
            body = _txt(page)
            if len(re.findall(r"(?m)(?:^|\s)(?:Q|Ｑ|質問)\s*\d*\s*[\.:：．]", body)) >= 3:
                d = doc_date(url, title + " " + h1, "", body) or (dates_in(body[:1500]) or [None])[0]
                if d:
                    found.setdefault(url, {"url": url, "label": (h1 or title)[:120], "date": d.isoformat(),
                                           "q": period_q(title + " " + h1 + " " + body[:800], fy_m), "kind": "html"})
        hit_here = False
        for u, lab, ctx in ls:
            if QA_RE.search(lab) or (QA_RE.search(u.rsplit("/", 1)[-1]) and re.search(r"説明会|決算|Earning|Result", ctx, re.I)):
                if FAQ_RE.search(lab) or FAQ_RE.search(ctx[-120:]):
                    continue
                kind = "pdf" if urllib.parse.urlparse(u).path.lower().endswith(".pdf") else "html"
                if WEBCAST.search(u) or (kind == "html" and WEBCAST.search(lab)):
                    continue                                 # 동영상·음성은 글이 아니다
                if u.split("#")[0].rstrip("/") in seen:
                    continue                                 # 자료실 페이지 자체를 가리키는 소식 줄
                q = period_q(lab + " " + ctx[-160:], fy_m) or ""
                d = doc_date(u, lab, ctx)
                if d and ((date.today() - d).days > KEEP_DAYS or d > date.today() + timedelta(days=2)):
                    continue
                if not q and not d:
                    q = period_q(urllib.parse.unquote(u), fy_m)
                found.setdefault(u, {"url": u, "label": (lab or ctx[-80:])[:120], "date": d.isoformat() if d else "",
                                     "q": q, "kind": kind})
                hit_here = True
                continue
            if (PRES_LINK.search(lab) and urllib.parse.urlparse(u).path.lower().endswith(".pdf")
                    and not WEBCAST.search(lab) and not ENG.search(lab + " " + u) and not FAQ_RE.search(lab)
                    and not re.search(r"中期経営|経営計画|事業説明|個人投資家|株主総会|統合報告|ESG|サステナ|技術説明|R&D|研究開発", lab)):
                q = period_q(lab + " " + ctx[-160:], fy_m) or ""
                d = doc_date(u, lab, ctx)
                if d and ((date.today() - d).days > KEEP_DAYS or d > date.today() + timedelta(days=2)):
                    continue
                if not q and not d:
                    q = period_q(urllib.parse.unquote(u), fy_m)
                found.setdefault(u, {"url": u, "label": (lab or ctx[-80:])[:120], "date": d.isoformat() if d else "",
                                     "q": q, "kind": "pdf", "pres": 1})
                continue
            if depth >= 3 or not _host_ok(u, roots) or NAV_SKIP.search(u):
                continue
            s = 0
            if NAV_STRONG.search(lab) or NAV_STRONG.search(urllib.parse.urlparse(u).path):
                s += 50
            elif NAV_TXT.search(lab) or re.search(r"/ir(?:/|$|\.)|investor", u, re.I):
                s += 15
            if s:
                queue.append((s - depth * 5, depth + 1, u))
        if hit_here:
            hosts.append(url)
    return list(found.values()), hosts, n


def html_text(raw):
    body = raw.decode("utf-8", "ignore")
    head = body[:3000].lower()
    if "shift_jis" in head or "shift-jis" in head:
        body = raw.decode("cp932", "ignore")
    body = re.sub(r"(?is)<(script|style|noscript|header|footer|nav)[^>]*>.*?</\1>", " ", body)
    body = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</tr>|</h\d>|</dt>|</dd>|</div>", "\n", body)
    body = re.sub(r"<[^>]+>", " ", body)
    import html as _h
    body = _h.unescape(body)
    return "\n".join(l.strip() for l in body.splitlines() if l.strip())


def doc_text(d, pages=60):
    """자료 한 건의 글. PDF 는 poppler(있으면) → 우리 해석기 순. 못 읽으면 ''."""
    import shutil
    import subprocess
    import pdftext
    raw = mi.get_bytes(d["url"], timeout=40)
    if not raw:
        return ""
    if raw[:5] == b"%PDF-" or d.get("kind") == "pdf":
        if shutil.which("pdftotext"):
            try:
                r = subprocess.run(["pdftotext", "-q", "-l", str(pages), "-enc", "UTF-8", "-", "-"], input=raw,
                                   capture_output=True, timeout=90)
                t = r.stdout.decode("utf-8", "ignore")
                if len(t.strip()) > 200:
                    return t
            except (subprocess.SubprocessError, OSError):
                pass
        try:
            return pdftext.extract_text(raw, max_pages=pages)
        except Exception:                                   # noqa: BLE001
            return ""
    return html_text(raw)


def qkey(q):
    return int(q[2:]) * 10 + int(q[0])


def settle(docs, ann_dates, fy_m, today, log=print):
    """찾은 자료에 분기를 붙이고 고른다.
    - 기간 표기(2027年3月期 第2四半期)가 있으면 그것, 없으면 날짜 → 바로 앞 실적 발표일 → 달력 분기.
    - 날짜도 기간도 없는 것은 앞에서부터 넷만 받아 첫 쪽에서 읽는다(자료실은 대개 새것이 위다). 그래도 모르면 버린다.
    - 너무 옛 분기(다섯 분기 전보다 앞)는 버린다. 한 분기에 PDF 가 있으면 HTML 줄은 버린다(목록 페이지일 때가 많다)."""
    looked = 0
    for d in sorted(docs, key=lambda d: bool(d.get("pres"))):        # 첫 쪽 읽기는 질의응답 자료부터
        if d.get("q"):
            continue
        if d.get("date"):
            d["q"] = cal_q(announce_for(date.fromisoformat(d["date"]), ann_dates))
            continue
        if looked >= 4:
            continue
        looked += 1
        t = doc_text(d, pages=1)[:4000]
        q = period_q(t, fy_m)
        ds = [x for x in dates_in(t) if x <= today]
        if not q and ds:
            q = cal_q(announce_for(ds[0], ann_dates))
        if ds:
            d["date"] = ds[0].isoformat()
        d["q"] = q
        log(f"    · 첫 쪽에서 읽음 {q or '모름'} {d['url'][:90]}")
    floor = qkey(cal_q(today)) - 13           # 다섯 분기 전까지
    docs = [d for d in docs if d.get("q") and qkey(d["q"]) >= floor]
    if any(not ENG.search(d["label"] + " " + d["url"]) for d in docs):   # 일본어판이 있으면 영어판은 뺀다
        docs = [d for d in docs if not ENG.search(d["label"] + " " + d["url"])]
    for d in docs:
        d["earn"] = 1 if EARN.search(d["label"] + " " + urllib.parse.unquote(d["url"])) else 0
    pdf_q = {d["q"] for d in docs if d["kind"] == "pdf" and not d.get("pres")}      # 슬라이드는 질의응답 HTML 을 밀어내지 않는다
    docs = [d for d in docs if d["kind"] == "pdf" or d["q"] not in pdf_q]
    # 슬라이드는 분기마다 하나(제목이 決算説明 인 것 먼저)
    keep, seen_q = [], set()
    for d in sorted(docs, key=lambda d: (not d.get("pres"), not re.search(r"決算説明|説明会資料", d["label"]))):
        if d.get("pres"):
            if d["q"] in seen_q:
                continue
            seen_q.add(d["q"])
        keep.append(d)
    return keep


def targets(today):
    e = json.load(open(HERE / "data" / "earnings.json", encoding="utf-8"))
    caps = json.load(open(HERE / "data" / "caps.json", encoding="utf-8"))
    caps = caps.get("caps", caps)
    names, sects, ann, fym = {}, {}, {}, {}
    for r in e["rows"]:
        names[r["code"]] = r["name"]
        m = re.match(r"(\d{1,2})月", r.get("fy") or "")
        if m:
            fym[r["code"]] = int(m.group(1))
        sects[r["code"]] = r.get("sector", "")
        ann.setdefault(r["code"], []).append(r["date"])
    # 7~11월 창 밖에 발표하는 회사(ユニクロ·セブン&アイ 등)는 earnings.json 에 없다 → TDnet 지난 일정·거래소 예정표로 채운다
    for f in ("earnings_jp_past.json", "earnings_jp_sched.json"):
        try:
            rows = json.load(open(HERE / "data" / f, encoding="utf-8"))["rows"]
        except Exception:
            continue
        for r in rows:
            c = r["code"]
            if c not in PRIORITY and c not in B2C:
                continue
            names.setdefault(c, r["name"])
            if c not in fym:
                m = re.match(r"(\d{1,2})月", r.get("fy") or "")
                if m:
                    fym[c] = int(m.group(1))
            sects.setdefault(c, r.get("sector", ""))
            if r["date"] not in ann.setdefault(c, []):
                ann[c].append(r["date"])
    cand = []
    for code in names:
        v = caps.get("jp:" + code)
        v = v if isinstance(v, (int, float)) else None
        if not v or markets.excluded("jp", names[code], sects[code], key="jp:" + code):
            continue
        cand.append((-v, code))
    cand.sort()
    out = [c for _, c in cand]
    # 전체로 넓혔어도(QA_N) 홈페이지 찾기가 시간 제한에 걸리면 시총 작은 회사는 늦게 온다 → 상위 200 바로 다음에 핵심 회사
    pri = [c for c in PRIORITY if c in names and not markets.excluded("jp", names[c], sects[c], key="jp:" + c)]
    out = out[:200] + [c for c in pri if c not in out[:200]] + [c for c in out[200:] if c not in pri]
    return out[:max(QA_N, 200 + len(pri))], names, ann, fym


def announce_for(d, dates):
    """자료 날짜 바로 앞(30일 안) 실적 발표일 — 없으면 자료 날짜 자체."""
    best = None
    for s in dates:
        x = date.fromisoformat(s)
        if x <= d and (d - x).days <= 30 and (best is None or x > best):
            best = x
    return best or d


def load():
    if OUT.exists():
        try:
            j = json.load(open(OUT, encoding="utf-8"))
            if j.get("v") == VER:
                return j
        except ValueError:
            pass
    return {"v": VER, "sites": {}, "docs": {}, "miss": {}, "homes": {}, "seen": {}}


def main():
    today = date.today()
    only = [a for a in sys.argv[1:] if re.fullmatch(r"[0-9A-Z]{4}", a)]
    rec = load()
    codes, names, ann, fym = targets(today)
    if only:
        codes = only
    codes = [c for c in codes if in_shard(c) and (not B2C_ONLY or c in B2C)]
    try:
        mon = json.load(open(MON_IR, encoding="utf-8")).get("homes") or {}
    except (OSError, ValueError):
        mon = {}
    try:                                                    # 손으로(에이전트가) 찾아 둔 IR 페이지·자료 주소(12/12) — 크롤러가 못 찾은 큰 회사
        seed = json.load(open(HERE / "data" / "qa_jp_seed.json", encoding="utf-8")).get("seed") or {}
    except (OSError, ValueError):
        seed = {}
    t0 = time.time()
    now = datetime.now(timezone.utc)

    def due(code):
        if only:
            return True
        if code in seed and not any(not d.get("pres") for d in rec["docs"].get(code) or []) and rec.get("seed_done", {}).get(code) != _sh(seed[code]):
            return True
        m = rec["miss"].get(code)
        if m and (today - date.fromisoformat(m[:10])).days < MISS_DAYS:
            return False
        if code not in rec.setdefault("pres_seen", {}):                # 슬라이드를 아직 안 찾아본 회사는 한 번 더 돈다
            return True
        s = rec["seen"].get(code)
        return not s or (now - datetime.fromisoformat(s)).total_seconds() > REVISIT_HOURS * 3600

    IR_GUESS = ("/ir/", "/ja/ir/", "/jp/ir/", "/ir/index.html", "/investors/", "/corporate/ir/", "/company/ir/")

    def starts(home):
        page = mi.get(home)
        ir = monir.find_ir(page, home) if page else ""
        if ir:
            return [ir, home]
        root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(home))
        return [root + g for g in IR_GUESS] + [home]       # 홈이 JS 로만 그리면 흔한 IR 자리를 두드려 본다

    def one(code):
        if time.time() - t0 > SECS:
            return code, None
        home = rec["homes"].get(code) or mon.get(code) or ((seed.get(code) or {}).get("pages") or [""])[0]
        if not home:
            return code, ("홈페이지 모름", [], [], 0, "")
        lg = print if only else (lambda *_: None)
        fm = fym.get(code, 3)
        sd = seed.get(code) or {}
        start = list(sd.get("pages") or []) + (list(rec["sites"].get(code) or []) or starts(home))
        docs, hosts, n = crawl(code, home, start, fm, log=lg)
        have = {d["url"] for d in docs}
        for x in (sd.get("qa") or []) + [dict(y, pres=True) for y in sd.get("pres") or []]:
            u = x.get("url") or ""
            if not u or u in have:
                continue
            dd = x.get("date") or ""
            try:
                if dd and (today - date.fromisoformat(dd)).days > KEEP_DAYS:
                    continue
            except ValueError:
                dd = ""
            docs.append({"url": u, "label": (x.get("label") or "")[:120], "date": dd, "q": period_q(x.get("label") or "", fm),
                         "kind": "pdf" if urllib.parse.urlparse(u).path.lower().endswith(".pdf") else "html",
                         **({"pres": True} if x.get("pres") else {})})
        if not docs and rec["sites"].get(code):            # 적어 둔 페이지에서 안 나오면 홈부터 다시
            docs, hosts, n2 = crawl(code, home, starts(home), fm, log=lg)
            n += n2
        docs = settle(docs, ann.get(code, []), fm, today, log=lg)
        return code, ("", docs, hosts, n, home)

    todo = [c for c in codes if due(c)]
    # 홈페이지는 먼저 하나씩 — 야후를 여럿이 동시에 두드리면 HTTPError 로 튕긴다(12/11 떠보기: 18곳 중 3곳)
    for code in list(todo):
        # 전체로 넓힌 뒤(12/12 회원님 "시총 작은 회사까지 다") 홈페이지 찾기만으로 한 번이 끝나지 않게 — 시간의 35% 를 넘기면 멈추고,
        # 홈페이지를 아직 모르는 회사는 이번엔 건너뛴다('홈페이지 모름'으로 적으면 열흘 동안 안 본다). 다음 실행이 이어서 찾는다.
        if time.time() - t0 > SECS * 0.35:
            todo = [c for c in todo if rec["homes"].get(c) or mon.get(c) or c in seed]
            print(f"  홈페이지 찾기 시간 끝 — 이번엔 홈페이지 아는 {len(todo)}곳만")
            break
        if not (rec["homes"].get(code) or mon.get(code)):
            for _ in range(2):
                if mi.profile_home(code, rec, today):
                    break
                rec.get("profile_miss", {}).pop(code, None)
                time.sleep(3)
            time.sleep(0.5)
    print(f"질의응답 찾기: 대상 {len(codes)}곳 중 이번 {len(todo)}곳")
    got_new = 0
    with ThreadPoolExecutor(max_workers=int(os.environ.get("QA_WORKERS", "6"))) as ex:
        for code, res in ex.map(one, todo):
            if res is None:
                continue
            why, docs, hosts, n, home = res
            if home:
                rec["homes"][code] = home
            rec["seen"][code] = now.isoformat(timespec="seconds")
            rec.setdefault("pres_seen", {})[code] = today.isoformat()
            if code in seed:
                rec.setdefault("seed_done", {})[code] = _sh(seed[code])      # 같은 seed 로는 다시 안 돈다
            if why or not docs:
                rec["miss"][code] = today.isoformat() + " " + (why or f"못 찾음({n}쪽)")
                print(f"  {code} {names.get(code, '')[:14]}: {why or '질의응답 못 찾음'} ({n}쪽)")
                continue
            rec["miss"].pop(code, None)
            if hosts:
                rec["sites"][code] = sorted(set(hosts))[:4]
            old = {d["url"]: d for d in rec["docs"].get(code, [])}
            for d in docs:
                if d["url"] not in old:
                    got_new += 1
                old[d["url"]] = d
            rec["docs"][code] = sorted(old.values(), key=lambda d: (qkey(d["q"]), d.get("date") or ""), reverse=True)
            qs = sorted({d["q"] for d in docs}, key=qkey, reverse=True)
            print(f"  {code} {names.get(code, '')[:14]}: {len(docs)}건 {' '.join(qs)} ({n}쪽)")
            if only:
                for d in docs:
                    print(f"      {d['q']} {d.get('date') or '-'} {d['kind']} {d['label'][:40]} {d['url']}")
    rec["ts"] = now.isoformat(timespec="seconds")
    rec["note"] = "결산설명회 질의응답 자료 주소 — 회사 IR 페이지에서 찾았다. 정리는 data/qa/ (ai_qa_jp.py)."
    have = sum(1 for c in codes if rec["docs"].get(c))
    print(f"찾은 회사 {have}/{len(codes)} · 새 자료 {got_new}건 · {int(time.time() - t0)}초")
    if not only or os.environ.get("QA_SAVE"):
        OUT.write_text(json.dumps(rec, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
