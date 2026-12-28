# -*- coding: utf-8 -*-
"""Equibles 콘퍼런스 대본이 얼마나 있는지 센다(무료 열쇠, 40건 안쪽). 공개 로그라 대본 글은 찍지 않는다."""
import collections
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai_qa_us as A

N = [0]


def get(path, **q):
    N[0] += 1
    req = urllib.request.Request("https://api.equibles.com/v1/" + path + ("?" + urllib.parse.urlencode(q) if q else ""),
                                 headers={"Authorization": "Bearer " + os.environ["EQUIBLES_KEY"].strip(), "User-Agent": "transcript-reader/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code} {path}: {e.read()[:300].decode('utf-8', 'replace')}")


if not os.environ.get("EQUIBLES_KEY", "").strip():
    sys.exit("EQUIBLES_KEY 가 비어 있다")
rows = []
for since, until in (("2026-11-28", "2026-12-28"), ("2026-09-01", "2026-10-01")):
    for typ in ("Conference", "FiresideChat"):
        off = 0
        while off < 800:
            d = get("investor-events/recent", since=since, until=until, eventType=typ, minMarketCap=3500000000, limit=100, offset=off)
            if not rows and d["data"]:
                print("칸:", sorted(d["data"][0]))
            rows += [dict(x, _w=since[:7], _t=typ) for x in d["data"]]
            off += 100
            if not d["meta"].get("hasMore"):
                break
tk = lambda x: x.get("ticker") or (x.get("stock") or {}).get("ticker") or ""
print("건수:", dict(collections.Counter((x["_w"], x["_t"]) for x in rows)))
by = collections.Counter(tk(x) for x in rows)
print("회사 수:", len(by), "· 우리 소비재·인터넷 회사:", sum(1 for c in by if A.consumer(c)))
for c in "NVDA MSFT GOOGL META AMZN AAPL NFLX UBER ABNB RBLX APP SPOT COST WMT NKE SBUX EL ELF ULTA CELH MNST KO PEP PG DECK ONON LULU CMG DASH AMD AVGO MU".split():
    print(c, by.get(c, 0), end=" | ")
print()
for x in [x for x in rows if x["_w"] == "2026-11" and tk(x) in ("NVDA", "MSFT", "UBER", "KO", "NKE", "ELF", "ABNB", "AMD")][:6]:
    d = get(f"investor-events/{x['id']}/speakers", limit=200)
    t = d["data"]
    print(tk(x), x["callDate"][:10], x["title"][:70], "| 말", len(t), "/", d["totalTurnCount"], "· 글자", sum(len(y["text"]) for y in t),
          "· 이름 있음", sum(1 for y in t if y.get("speakerName")), "· 직함 있음", sum(1 for y in t if y.get("speakerRole")))
print("쓴 요청", N[0])
