# -*- coding: utf-8 -*-
"""한 번짜리 — 해외 월매출을 내는 회사들의 옛 월차 자료를 칸·좌표 그대로 떠 온다(읽는 규칙을 실제 자료로 만들려고). 끝나면 지운다."""
import json
import re
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pdftext
import scrape_mon_hist as H
import scrape_mon_jp as M

D = Path(__file__).parent / "data"
RB = {}


def allowed(url):
    p = urllib.parse.urlsplit(url)
    if p.netloc not in RB:
        r = urllib.robotparser.RobotFileParser()
        b = M.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=20)
        r.parse((b or b"").decode("utf-8", "replace").splitlines())
        RB[p.netloc] = r
    return RB[p.netloc].can_fetch("Mozilla/5.0", url)


def xlsx(b):
    import io
    import zipfile
    from xml.etree import ElementTree as E
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(b))
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in E.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            ss.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    out = []
    for n in sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", x)):
        rows = []
        for r in E.fromstring(z.read(n)).iter("{%s}row" % ns["m"]):
            row = []
            for c in r.findall("m:c", ns):
                v = c.find("m:v", ns)
                if v is None or v.text is None:
                    continue
                row.append([c.get("r"), ss[int(v.text)] if c.get("t") == "s" else v.text])
            if row:
                rows.append(row)
        out.append(rows)
    return out


def dump(url):
    b = M.get(url, timeout=60)
    time.sleep(0.3)
    if not b:
        return None
    if b[:5] == b"%PDF-":
        return {"pdf": [[[round(a), round(e), t] for a, e, t in r] if r else None for r in pdftext.poppler_cells(b, 12, box=True)]}
    if b[:2] == b"PK":
        return {"xlsx": xlsx(b)}
    return {"html": b.decode("utf-8", "replace")[:200000]}


def main():
    out = {}
    for c in ("3415", "4343", "7625", "7865", "2654", "6036", "4680", "3548"):
        items = H.listing(c) or []
        time.sleep(0.5)
        with ThreadPoolExecutor(3) as ex:
            urls = [f"https://www2.jpx.co.jp/disc/{c}0/{it['fn']}" for it in items]
            for it, u, d in zip(items, urls, ex.map(dump, urls)):
                out.setdefault(c, []).append({"date": it["date"], "title": it["title"], "url": u, **(d or {"miss": 1})})
        print(c, len(items), sum(1 for x in out.get(c, []) if "miss" not in x))
    pages = {"3591": "https://www.wacoalholdings.jp/ir/monthlydata/", "3382": "https://www.7andi.com/ir/financial/monthly_highlight.html",
             "8029": "https://www.look-holdings.jp/irinfo/monthly/", "3068": "https://www.wdi.co.jp/ir/monthly.html"}
    for c, p in pages.items():
        if not allowed(p):
            print(c, "robots 거절", p)
            continue
        b = M.get(p, timeout=40)
        if not b:
            print(c, "못 받음", p)
            continue
        h = b.decode("utf-8", "replace")
        out[c] = [{"url": p, "html": h[:150000]}]
        links = []
        for m in re.finditer(r'href="([^"]+\.(?:pdf|xlsx?)(?:\?[^"]*)?)"', h, re.I):
            u = urllib.parse.urljoin(p, m.group(1).replace("&amp;", "&"))
            if u not in links and re.search(r"month|mh/|\d{6}|00\.pdf", u, re.I):
                links.append(u)
        ok = [u for u in links if allowed(u)]
        print(c, "링크", len(links), "허용", len(ok), links[:3])
        for u in ok[:40]:
            out[c].append({"url": u, **(dump(u) or {"miss": 1})})
    (D / "mon_ov_scan.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
