# -*- coding: utf-8 -*-
"""한 번짜리 — 월매출을 내는 일본 회사의 최근 월차 자료에서 '해외' 줄이 있는 곳을 찾는다(결과를 보고 정식 수집기를 만든 뒤 지운다)."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pdftext
import scrape_mon_jp as M

D = Path(__file__).parent / "data"
OV = re.compile(r"海外|国外|グローバル|米国|北米|アジア|ASEAN|アセアン|中国(?!地方|・四国|四国|エリア|電力)|台湾|韓国|香港|欧州|ベトナム|インドネシア|シンガポール|マレーシア|フィリピン|アメリカ|ハワイ|国際線|USA|U\.S\.|overseas", re.I)
load = lambda n: json.loads((D / n).read_text(encoding="utf-8"))


def lines_pdf(b):
    return ["\t".join(c for _x, c in r) for r in pdftext.poppler_cells(b, 12)]


def lines_html(b):
    m = re.search(rb"charset=[\"']?([\w-]+)", b[:3000])
    s = b.decode((m.group(1).decode() if m else "utf-8"), "replace")
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)</t[dh]>", "\t", s)
    s = re.sub(r"(?i)<br\s*/?>|</(tr|p|div|li|h\d)>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s).replace("&nbsp;", " ")
    return [re.sub(r"[ \r\u3000]+", " ", x).strip() for x in s.split("\n") if x.strip()]


def one(job):
    code, name, date, title, url = job
    b = M.get(url, timeout=40)
    if not b:
        return job, None
    try:
        L = lines_pdf(b) if b[:5] == b"%PDF-" else lines_html(b)
    except Exception as e:                                # noqa: BLE001
        return job, [f"!{type(e).__name__}"]
    return job, L


def main():
    jobs = []
    rows = [r for r in load("monthly_jp.json")["rows"] if r.get("doc")]
    seen = {}
    for r in sorted(rows, key=lambda r: r["date"], reverse=True):
        key = re.sub(r"[\d０-９]+", "#", r["title"])
        s = seen.setdefault(r["code"], set())
        if key in s or len(s) >= 3:
            continue
        s.add(key)
        jobs.append((r["code"], r.get("name", ""), r["date"], r["title"], r["doc"]))
    N = load("monthly_nums_jp.json")["codes"]
    for c, v in N.items():                                # 목록에서 밀려난 회사 — 가장 새 공시 하나
        if c not in seen and v.get("months"):
            m = max(v["months"].values(), key=lambda m: m.get("day", ""))
            jobs.append((c, v.get("name", ""), m["day"], "", m["doc"]))
    I, C = load("monthly_ir_jp.json"), load("monthly_coverage_jp.json")["codes"]
    for c in sorted(set(I["codes"]) | set(C)):
        v = I["codes"].get(c) or {}
        us = {v.get("page"), (C.get(c) or {}).get("source_url"), ((I.get("sites") or {}).get(c) or {}).get("page")}
        if v.get("months"):
            us.add(v["months"][max(v["months"])].get("doc"))
        for u in us:
            if u and u.startswith("http"):
                jobs.append((c, v.get("name", ""), "", "IR", u))
    jobs = list({j[4]: j for j in jobs}.values())
    print("볼 자료", len(jobs))
    out, bad, t0 = {}, {}, time.time()
    with ThreadPoolExecutor(6) as ex:
        for (code, name, date, title, url), L in ex.map(one, jobs):
            if not L:
                bad.setdefault(code, []).append(url)
                continue
            hit = [i for i, x in enumerate(L) if OV.search(x)]
            if hit:
                out.setdefault(code, []).append({"name": name, "date": date, "title": title, "url": url,
                                                 "hits": [L[i][:300] for i in hit][:30], "text": "\n".join(L)[:9000]})
    (D / "mon_ov_scan.json").write_text(json.dumps({"hit": out, "bad": bad, "n": len(jobs)}, ensure_ascii=False), encoding="utf-8")
    print("해외 낱말", len(out), "곳 · 못 받음", len(bad), "곳 ·", round(time.time() - t0), "초")


if __name__ == "__main__":
    main()
