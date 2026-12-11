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
QA_N = int(os.environ.get("QA_N", "200"))
SECS = int(os.environ.get("QA_SECS", "1500"))
MAX_PAGES = int(os.environ.get("QA_PAGES", "28"))      # 한 회사에서 보는 페이지 수 상한
MISS_DAYS = int(os.environ.get("QA_MISS_DAYS", "10"))
REVISIT_HOURS = float(os.environ.get("QA_REVISIT_HOURS", "20"))
KEEP_DAYS = 430                                         # 이보다 옛 자료는 안 적는다(4분기 + 여유)

QA_RE = re.compile(r"質疑応答|質疑|Ｑ\s*＆\s*Ａ|Q\s*&(?:amp;)?\s*A|Q＆A|ＱＡ|主な(?:ご)?質問|一問一答|質問と回答|"
                   r"書き起こし|書起こし|ログミー|トランスクリプト|transcript", re.I)
FAQ_RE = re.compile(r"よくある|FAQ|ＦＡＱ|お問い?合わせ|個人投資家向けQ|株式に関する|株主様からの|"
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


def url_date(u):
    path = urllib.parse.urlparse(u).path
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


def crawl(code, home, start_pages, log=print):
    """홈(또는 지난번에 찾은 페이지)에서 시작해 질의응답 자료를 찾는다 → (자료들, 자료가 걸린 페이지들, 본 페이지 수)."""
    roots = {_root(home)} | {_root(p) for p in start_pages}
    seen, found, hosts = set(), {}, []
    queue = [(1000, 0, p) for p in start_pages]
    n = 0
    while queue and n < MAX_PAGES:
        queue.sort(key=lambda x: (-x[0], x[1]))
        score, depth, url = queue.pop(0)
        key = url.split("#")[0].rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        page = mi.get(url)
        n += 1
        if not page:
            continue
        ls = links(page, url) + eir_links(page, url)
        # 페이지 자체가 질의응답이면(본문에 Q/A 가 여러 번) 그 페이지가 자료다
        title = _txt((re.search(r"(?is)<title[^>]*>(.*?)</title>", page) or [None, ""])[1] if re.search(r"(?is)<title", page) else "")
        h1 = _txt((re.search(r"(?is)<h1[^>]*>(.*?)</h1>", page) or [None, ""])[1] if re.search(r"(?is)<h1", page) else "")
        if QA_RE.search(title + " " + h1) and not FAQ_RE.search(title + " " + h1):
            body = _txt(page)
            if len(re.findall(r"(?m)(?:^|\s)(?:Q|Ｑ|質問)\s*\d*\s*[\.:：．]", body)) >= 3:
                d = doc_date(url, title + " " + h1, "", body) or (dates_in(body[:1500]) or [None])[0]
                if d:
                    found.setdefault(url, {"url": url, "label": (h1 or title)[:120], "date": d.isoformat(), "kind": "html"})
        hit_here = False
        for u, lab, ctx in ls:
            if QA_RE.search(lab) or (QA_RE.search(u.rsplit("/", 1)[-1]) and re.search(r"説明会|決算", ctx)):
                if FAQ_RE.search(lab) or FAQ_RE.search(ctx[-120:]):
                    continue
                d = doc_date(u, lab, ctx)
                if not d:
                    log(f"    · 날짜 못 읽음 {u[:90]} [{lab[:30]}]")
                    continue
                if (date.today() - d).days > KEEP_DAYS or d > date.today() + timedelta(days=2):
                    continue
                kind = "pdf" if urllib.parse.urlparse(u).path.lower().endswith(".pdf") else "html"
                found.setdefault(u, {"url": u, "label": lab[:120] or ctx[-80:], "date": d.isoformat(), "kind": kind})
                hit_here = True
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


def targets(today):
    e = json.load(open(HERE / "data" / "earnings.json", encoding="utf-8"))
    caps = json.load(open(HERE / "data" / "caps.json", encoding="utf-8"))
    caps = caps.get("caps", caps)
    names, sects, ann = {}, {}, {}
    for r in e["rows"]:
        names[r["code"]] = r["name"]
        sects[r["code"]] = r.get("sector", "")
        ann.setdefault(r["code"], []).append(r["date"])
    cand = []
    for code in names:
        v = caps.get("jp:" + code)
        v = v if isinstance(v, (int, float)) else None
        if not v or markets.excluded("jp", names[code], sects[code], key="jp:" + code):
            continue
        cand.append((-v, code))
    cand.sort()
    return [c for _, c in cand[:QA_N]], names, ann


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
    codes, names, ann = targets(today)
    if only:
        codes = only
    try:
        mon = json.load(open(MON_IR, encoding="utf-8")).get("homes") or {}
    except (OSError, ValueError):
        mon = {}
    t0 = time.time()
    now = datetime.now(timezone.utc)

    def due(code):
        if only:
            return True
        m = rec["miss"].get(code)
        if m and (today - date.fromisoformat(m[:10])).days < MISS_DAYS:
            return False
        s = rec["seen"].get(code)
        return not s or (now - datetime.fromisoformat(s)).total_seconds() > REVISIT_HOURS * 3600

    def one(code):
        if time.time() - t0 > SECS:
            return code, None
        home = rec["homes"].get(code) or mon.get(code) or ""
        if not home:
            home = mi.profile_home(code, rec, today)
        if not home:
            return code, ("홈페이지 모름", [], [], 0)
        start = list(rec["sites"].get(code) or [])
        if not start:
            page = mi.get(home)
            ir = monir.find_ir(page, home) if page else ""
            start = [ir] if ir else []
            start.append(home)
        docs, hosts, n = crawl(code, home, start, log=(print if only else (lambda *_: None)))
        if not docs and rec["sites"].get(code):            # 적어 둔 페이지에서 안 나오면 홈부터 다시
            page = mi.get(home)
            ir = monir.find_ir(page, home) if page else ""
            docs, hosts, n2 = crawl(code, home, [x for x in (ir, home) if x])
            n += n2
        return code, ("", docs, hosts, n, home)

    todo = [c for c in codes if due(c)]
    print(f"질의응답 찾기: 대상 {len(codes)}곳 중 이번 {len(todo)}곳")
    got_new = 0
    with ThreadPoolExecutor(max_workers=int(os.environ.get("QA_WORKERS", "6"))) as ex:
        for code, res in ex.map(one, todo):
            if res is None:
                continue
            why, docs, hosts, n = res[:4]
            if res[4:]:
                rec["homes"][code] = res[4]
            rec["seen"][code] = now.isoformat(timespec="seconds")
            if why or not docs:
                rec["miss"][code] = today.isoformat() + " " + (why or f"못 찾음({n}쪽)")
                print(f"  {code} {names.get(code, '')[:14]}: {why or '질의응답 못 찾음'} ({n}쪽)")
                continue
            rec["miss"].pop(code, None)
            if hosts:
                rec["sites"][code] = sorted(set(hosts))[:4]
            have = {d["url"] for d in rec["docs"].get(code, [])}
            for d in docs:
                d["q"] = cal_q(announce_for(date.fromisoformat(d["date"]), ann.get(code, [])))
                if d["url"] not in have:
                    rec["docs"].setdefault(code, []).append(d)
                    got_new += 1
            rec["docs"][code].sort(key=lambda d: d["date"], reverse=True)
            qs = sorted({d["q"] for d in docs}, reverse=True)
            print(f"  {code} {names.get(code, '')[:14]}: {len(docs)}건 {' '.join(qs)} ({n}쪽)")
            if only:
                for d in docs:
                    print(f"      {d['q']} {d['date']} {d['kind']} {d['label'][:40]} {d['url']}")
    rec["ts"] = now.isoformat(timespec="seconds")
    rec["note"] = "결산설명회 질의응답 자료 주소 — 회사 IR 페이지에서 찾았다. 정리는 data/qa/ (ai_qa_jp.py)."
    have = sum(1 for c in codes if rec["docs"].get(c))
    print(f"찾은 회사 {have}/{len(codes)} · 새 자료 {got_new}건 · {int(time.time() - t0)}초")
    if not only or os.environ.get("QA_SAVE"):
        OUT.write_text(json.dumps(rec, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
