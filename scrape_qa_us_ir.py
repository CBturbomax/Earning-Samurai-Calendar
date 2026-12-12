"""미국 소비재·B2C·인터넷 회사 컨콜 원문 — 모틀리풀에 빠진 분기를 회사 IR 사이트에서 채운다.

12/12 회원님 "미국은 소비재·B2C(로블록스·에어비앤비·스포티파이·앱러빈·유니티) 시총 5조 원 이상부터 다,
출처는 못 찾겠으면 다른 걸로". 모틀리풀은 2026년 7월·9월 원문이 거의 없다(사이트맵 214·219건 — 로블록스·앱러빈 2Q26 없음).
회사 IR 은 대개 공식 대본(Transcript PDF)을 올린다(로블록스는 q4cdn 의 doc_financials/2026/q2/…Transcript…pdf).

  1. 대상: ai_qa_us.consumer() 회사 중 data/qa_us.json 에 최근 13개월 원문이 4분기가 안 되는 곳.
  2. 홈페이지: 야후 assetProfile 의 website(한 번 찾으면 data/qa_us_ir.json 에 적어 둔다).
  3. 찾는 길: (가) Q4 IR 사이트의 공개 목록 피드(FinancialReport.svc) → (나) IR 페이지를 몇 쪽 훑어 'transcript' 링크.
  4. 날짜: 주소의 20260730 같은 숫자, 없으면 PDF 첫 쪽의 'July 30, 2026'. 회계 분기(Q2 2026)는 이름·주소에서.
  5. 찾은 대본은 data/qa_us.json 의 그 회사 목록에 더한다(그 분기가 이미 있으면 안 더한다). 분기 이름은 scrape_qa_us.relabel.
표준 라이브러리만. 없는 분기를 지어내지 않는다 — 날짜를 못 읽은 대본은 버린다.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

import scrape_qa_us as U

HERE = Path(__file__).resolve().parent
QA = HERE / "data" / "qa_us.json"
OUT = HERE / "data" / "qa_us_ir.json"
SECS = int(os.environ.get("QA_IR_SECS", "600"))
PAGES = int(os.environ.get("QA_IR_PAGES", "18"))
KEEP_DAYS = 420
UA = U.UA
Q4KEY = "BF185719B0464B3CB809D23926182246"      # Q4 IR 사이트들이 페이지에 그대로 싣는 공개 위젯 열쇠(비밀 아님)
MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
NAV = re.compile(r"invest|financial|quarter|result|earning|event|presentation|report|webcast|news", re.I)
SKIP = re.compile(r"annual[- ]meeting|shareholder[- ]meeting|investor[- ]day|analyst[- ]day|conference(?!-call)|"
                  r"fireside|summit|proxy|10-?k|10-?q|sustainab|esg|careers|privacy|cookie|\.(?:jpg|png|zip|xlsx?|mp3|mp4)\b", re.I)


def get(url, timeout=30, binary=False):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(25_000_000)
            return raw if binary else raw.decode("utf-8", "replace"), r.geturl()
    except Exception:                                       # noqa: BLE001
        return (b"" if binary else ""), url


def reg(host):
    p = (host or "").lower().split(":")[0].split(".")
    return ".".join(p[-3:]) if len(p) >= 3 and p[-2] in ("co", "com") and len(p[-1]) == 2 else ".".join(p[-2:])


def fq_of(text):
    """'Q2 2026' · 'Second Quarter 2026' · '2026/q2' · 'q2-2026' → 'Q2 2026'. 못 읽으면 ''."""
    t = text.lower()
    for pat in (r"\bq([1-4])\s*(?:fy\s*)?'?(20\d{2})", r"\bq([1-4])[\s_\-/]*(?:fy)?(20\d{2})", r"(20\d{2})[\s_\-/]*q([1-4])\b",
                r"\b(first|second|third|fourth|1st|2nd|3rd|4th)[\s\-]+(?:fiscal[\s\-]+)?quarter[\s,\-]+(?:fiscal[\s\-]+)?(?:year[\s\-]+)?(20\d{2})",
                r"\bfy\s*(20\d{2})\s*q([1-4])", r"\bq([1-4])\s*fy\s*(\d{2})\b"):
        m = re.search(pat, t)
        if not m:
            continue
        a, b = m.group(1), m.group(2)
        if a.isdigit() and len(a) == 4:
            a, b = b, a
        n = ORD.get(a, None) or int(a)
        y = int(b) if len(b) == 4 else 2000 + int(b)
        return f"Q{n} {y}"
    return ""


def date_of(text):
    """주소·제목 속 날짜(20260730 · 2026-07-30 · July 30, 2026). 못 읽으면 None."""
    for m in re.finditer(r"(?<!\d)(20\d{2})[-_/]?(0[1-9]|1[0-2])[-_/]?(0[1-9]|[12]\d|3[01])", text):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m = re.search(r"\b(" + "|".join(MONTHS) + r")\.?\s+(\d{1,2}),?\s+(20\d{2})", text, re.I)
    if m:
        try:
            return date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            pass
    return None


def pdf_date(url):
    """PDF 첫 쪽에서 콜 날짜."""
    import scrape_qa_jp as J
    try:
        t = J.doc_text({"url": url, "kind": "pdf"}, pages=2)
    except Exception:                                       # noqa: BLE001
        return None, ""
    return date_of(t[:4000]), t[:4000]


def q4_feed(base):
    """Q4 IR 사이트의 공개 목록 피드에서 대본 문서. [(제목, 주소, 날짜문자열)]"""
    out = []
    for path in ("/feed/FinancialReport.svc/GetFinancialReportList", "/feed/Event.svc/GetEventList"):
        q = {"apiKey": Q4KEY, "LanguageId": "1", "pageSize": "-1", "includeTags": "true",
             "year": "-1", "reportSubType": "", "reportTypes": "", "includeFinancialReports": "true",
             "eventSelection": "3", "sortOperator": "1", "includeAttachments": "true"}
        raw, _ = get(base + path + "?" + urllib.parse.urlencode(q), timeout=25)
        if not raw or not raw.lstrip().startswith("{"):
            continue
        try:
            js = json.loads(raw)
        except ValueError:
            continue
        for it in js.get("GetFinancialReportListResult") or js.get("GetEventListResult") or []:
            title = it.get("ReportTitle") or it.get("Title") or ""
            when = it.get("ReportDate") or it.get("StartDate") or ""
            docs = (it.get("Documents") or []) + (it.get("Attachments") or [])
            for d in docs:
                lab = " ".join(str(d.get(k) or "") for k in ("DocumentTitle", "Title", "DocumentCategory", "Type"))
                u = d.get("DocumentPath") or d.get("Url") or ""
                if u and re.search(r"transcript", lab + " " + u, re.I):
                    out.append((title + " " + lab, urllib.parse.urljoin(base, u), when))
    return out


def crawl(home):
    """홈 → IR 페이지 몇 쪽 → transcript 링크. [(제목, 주소)]"""
    pu = urllib.parse.urlparse(home if "://" in home else "https://" + home)
    root = reg(pu.netloc)
    starts = [f"{pu.scheme}://{pu.netloc}/"] + [f"https://{p}.{root}/" for p in ("investors", "investor", "ir")]
    queue = [(0, s) for s in starts]
    seen, found, n = set(), {}, 0
    while queue and n < PAGES:
        queue.sort(key=lambda x: x[0])
        _s, url = queue.pop(0)
        k = url.split("#")[0].rstrip("/")
        if k in seen:
            continue
        seen.add(k)
        raw, final = get(url, timeout=20)
        n += 1
        if not raw or "<" not in raw[:2000]:
            continue
        for m in re.finditer(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", raw, re.S | re.I):
            u = urllib.parse.urljoin(final, m.group(1).strip())
            lab = " ".join(re.sub(r"<[^>]+>", " ", m.group(2)).split())[:160]
            ctx = " ".join(re.sub(r"<[^>]+>", " ", raw[max(0, m.start() - 300):m.start()]).split())[-120:]
            host = urllib.parse.urlparse(u).netloc.lower()
            if re.search(r"transcript", lab + " " + u, re.I) and not SKIP.search(lab + " " + u):
                found.setdefault(u, (ctx + " | " + lab, u))
                continue
            if reg(host) != root or SKIP.search(u) or not u.startswith("http"):
                continue
            if NAV.search(lab + " " + u):
                score = 0 if re.search(r"quarter|result|earning", lab + u, re.I) else 1 if re.search(r"invest", lab + u, re.I) else 2
                queue.append((score, u))
    if not found:                                        # IR 이 Q4 면 목록이 JS 로만 온다 → 공개 피드
        for s in [x for x in seen if re.search(r"//(?:investors?|ir)\.", x)] or starts[1:]:
            b = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(s))
            for t, u, w in q4_feed(b):
                found.setdefault(u, (t + " " + w, u))
            if found:
                break
    return list(found.values()), n


def main():
    import ai_qa_us as A
    only = [a for a in sys.argv[1:] if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", a)]
    today = date.today()
    t0 = time.time()
    qa = json.loads(QA.read_text(encoding="utf-8"))
    try:
        rec = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rec = {}
    rec.setdefault("homes", {})
    rec.setdefault("seen", {})
    _codes, _alias, names, ends = U.targets()
    caps = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8"))
    cands = sorted({k[3:] for k in caps.get("sectors", {}) if k.startswith("us:")} | A.NET, key=lambda c: -A._cap(c))
    todo = []
    for c in (only or cands):
        if not only and not A.consumer(c):
            continue
        recent = {d["q"] for d in qa["docs"].get(c, []) if (today - date.fromisoformat(d["date"])).days <= 400}
        if len(recent) >= 4 and not only:
            continue
        s = rec["seen"].get(c)
        if s and (today - date.fromisoformat(s)).days < 6 and not only:
            continue
        todo.append(c)
    print(f"IR 대본 찾기: 소비재 5조 원↑ 중 4분기가 안 되는 {len(todo)}곳")
    import scrape_caps

    def one(c):
        if time.time() - t0 > SECS:
            return c, None, 0
        home = rec["homes"].get(c)
        if not home:
            try:
                home = str(scrape_caps.asset_profile(c.replace(".", "-")).get("website") or "").strip()
            except Exception:                               # noqa: BLE001
                home = ""
            if not home:                                   # 야후가 잠깐 막힌 것일 수 있다 — 다음 실행에 다시(봤다고 적지 않는다)
                print(f"  {c}: 홈페이지 주소를 못 얻음")
                return c, None, 0
            rec["homes"][c] = home
        links, n = crawl(home)
        got = []
        for lab, u in links:
            fq = fq_of(lab + " " + urllib.parse.unquote(u))
            d = date_of(urllib.parse.unquote(u)) or date_of(lab)
            head = ""
            if (not d or not fq) and re.search(r"\.pdf(?:$|\?)", u, re.I):
                d2, head = pdf_date(u)
                d = d or d2
                fq = fq or fq_of(head)
            if not d or (today - d).days > KEEP_DAYS or d > today + timedelta(days=2):
                continue
            got.append({"date": d.isoformat(), "url": u, "fq": fq, "src": "ir",
                        "kind": "pdf" if re.search(r"\.pdf(?:$|\?)", u, re.I) or head else "html"})
        return c, got, n

    rec.setdefault("docs", {})
    with ThreadPoolExecutor(8) as ex:
        for c, got, n in ex.map(one, todo):
            if got is None:
                continue
            rec["seen"][c] = today.isoformat()
            if not got:
                print(f"  {c}: 대본 못 찾음 ({n}쪽) {rec['homes'].get(c, '')}")
                continue
            old = {d["url"]: d for d in rec["docs"].get(c, [])}
            for g in got:
                old.setdefault(g["url"], g)
            rec["docs"][c] = sorted(old.values(), key=lambda d: d["date"], reverse=True)[:8]
            print(f"  {c} {names.get(c, '')[:20]}: IR 대본 {len(got)}건 ({n}쪽)")
            if only:
                for g in got:
                    print(f"      {g['date']} {g['fq'] or '-'} {g['url']}")
    # 모틀리풀 목록은 돌 때마다 새로 쓰이니, 찾아 둔 IR 대본을 매번 다시 끼운다(빈 분기에만)
    added = 0
    for c, ir in rec["docs"].items():
        ir = [d for d in ir if (today - date.fromisoformat(d["date"])).days <= KEEP_DAYS]
        if not ir:
            continue
        have = qa["docs"].setdefault(c, [])
        urls = {d["url"] for d in have}
        tmp = [dict(x) for x in have] + [dict(x) for x in ir if x["url"] not in urls]
        U.relabel(tmp, ends.get(c))
        qs = {x["q"] for x in tmp[:len(have)]}
        keep = []
        for x in sorted(tmp[len(have):], key=lambda x: x["date"], reverse=True):
            if x["q"] not in qs:
                qs.add(x["q"])
                keep.append(x)
        if keep:
            qa["docs"][c] = sorted(have + keep, key=lambda d: U.qkey(d["q"]), reverse=True)[:U.KEEP_Q]
            added += len(keep)
            print(f"  + {c}: {' '.join(x['q'] for x in keep)}")
    rec["ts"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    rec["note"] = "미국 소비재 회사 IR 의 컨콜 대본 — 모틀리풀에 빠진 분기를 채운다(scrape_qa_us_ir.py)."
    print(f"IR 대본으로 새로 채운 분기 {added}건 · {int(time.time() - t0)}초")
    if not only or os.environ.get("QA_SAVE"):
        OUT.write_text(json.dumps(rec, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
        QA.write_text(json.dumps(qa, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
