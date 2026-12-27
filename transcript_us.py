# -*- coding: utf-8 -*-
"""미국 어닝콜 **전문** — 모틀리풀 원문 페이지를 말한 사람 덩어리로 나눈다(상세창 컨콜 탭의 「전문」).

저장소에 쌓지 않는다: 원문 8천여 건 × 60KB 안팎이면 GitHub Pages 한도를 넘는다. 실시간 서버(`/api/ts?u=`)가 화면에서 누를 때 받아 준다.
받는 주소는 모틀리풀 컨콜 원문뿐이다(`ok`) — 아무 주소나 대신 받아 주는 구멍이 되지 않게.

    python transcript_us.py <원문 주소>     # 사람별 줄 수·앞부분을 찍는다
"""
import html
import re
import sys
import urllib.request

URL = re.compile(r"https://www\.fool\.com/earnings/call-transcripts/20\d{2}/\d{2}/\d{2}/[a-z0-9-]+/")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"   # scrape_qa_us 와 같은 것
SPK = re.compile(r"(?is)^\s*<(strong|b)>\s*([^<>]{2,80}?)\s*(?::\s*</\1>|</\1>\s*:)")
FIRSTQ = (r"(?i)(?:our|the|your) first question|first question (?:comes|is|will)|first (?:question )?(?:comes )?from the line",
          r"(?i)question[- ]and[- ]answer|q\s*&\s*a (?:session|portion)|open (?:up )?(?:the (?:call|line|floor)s? )?(?:for|to) (?:your )?questions")


def ok(u):
    return bool(URL.fullmatch(u or ""))


def fetch(u):
    """원문 페이지 HTML. 화면에서 사람이 기다리므로 한 번만, 20초까지."""
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(4_000_000).decode("utf-8", "replace")


def _tx(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def _section(raw, name):
    """제목(h2)이 name 인 대목의 HTML — 다음 h2 또는 글 끝까지."""
    m = re.search(r"(?is)<h2[^>]*>\s*" + name + r"\s*</h2>(.*?)(?=<h2\b|<aside\b|</article>|$)", raw)
    return m.group(1) if m else ""


def roles(raw):
    """「Call participants」 목록 → {이름: 직함}. 회사 쪽 사람만 실린다."""
    out = {}
    for li in re.findall(r"(?is)<li[^>]*>(.*?)</li>", _section(raw, r"call participants")):
        m = re.match(r"(.+)\s[—–-]\s(.+)$", _tx(li))        # 옛 글은 ' — ', 2026년 가을부터 ' - ' (직함 속 줄표가 있어 마지막 것으로 나눈다)
        if m:
            out[m.group(2).strip()] = m.group(1).strip()
    return out


def parse(raw):
    """원문 HTML → {"turns": [{"s": 사람, "r": 직함, "k": ""|"q"|"a"|"o", "p": [문단]}], "qa": 질의응답이 시작되는 덩어리 번호}.
    못 나누면 None — 반쪽 글을 전문인 척 내지 않는다."""
    body = _section(raw, r"full conference call transcript")
    turns = []
    for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", body):
        m = SPK.match(p)
        if m:
            turns.append({"s": _tx(m.group(2)), "p": []})
            p = p[m.end():]
        t = _tx(p)
        if t and turns:
            turns[-1]["p"].append(t)
    turns = [t for t in turns if t["p"]]
    if len(turns) < 3 or sum(len(x) for t in turns for x in t["p"]) < 3000:
        return None
    who = roles(raw)
    qa = seen = 0
    for pat in FIRSTQ:
        seen = 0
        for i, t in enumerate(turns):                  # 인사말의 "발표 뒤 질문 받겠다"는 건너뛴다(앞 2,000자)
            s = " ".join(t["p"])
            if any(seen + m.start() >= 2000 for m in re.finditer(pat, s)):
                qa = i
                break
            seen += len(s)
        if qa:
            break
    # 회사 사람 = 참석자 목록에 있거나 발표 때 말한 사람. 질문자 = 사회자(또는 회사 IR)가 막 불러 세운 사람.
    # 둘 다 아니면 표시를 안 단다 — 목록에 없는 임원(조메트리 사장)이 질문자로 찍혔다(12/27).
    # 사회자가 제 이름(Sarah)으로 적힌 글도 있다 — "다음 질문은 ○○" 를 두 번 넘게 말했고 회사 목록에 없으면 사회자.
    n = {}
    for t in turns:
        if t["s"] not in who and re.search(r"(?i)\b(?:first|next|final|last) question\b.{0,60}\bfrom\b|\bfrom the line of\b", " ".join(t["p"])):
            n[t["s"]] = n.get(t["s"], 0) + 1
    host = {s for s, c in n.items() if c > 2}
    op = lambda t: t["s"] in host or bool(re.match(r"(?i)(?:conference )?operator\b", t["s"]))
    firm = set(who) | {t["s"] for t in turns[:qa] if not op(t)}
    ask = set()
    for i, t in enumerate(turns):
        t["r"] = who.get(t["s"], "")
        t["k"] = "o" if op(t) else ""
        if not qa or i <= qa or t["k"]:
            continue
        if t["s"] in firm:
            t["k"] = "a"
            continue
        b = turns[i - 1]
        if t["s"] in ask or re.search(r"(?i)\banalyst\b", t["s"]) or op(b) or (
                b["s"] in firm and re.search(r"\b" + re.escape(t["s"].split()[-1]) + r"\b", " ".join(b["p"]))):
            ask.add(t["s"])
            t["k"] = "q"
    return {"turns": turns, "qa": qa}


if __name__ == "__main__":
    d = parse(fetch(sys.argv[1])) if ok(sys.argv[1]) else None
    print("못 읽음" if not d else f"덩어리 {len(d['turns'])} · 질의응답 {d['qa']}번부터")
    for t in (d or {}).get("turns", [])[:12]:
        print(f"[{t['k'] or '-'}] {t['s']} ({t['r']}): {t['p'][0][:90]}")
