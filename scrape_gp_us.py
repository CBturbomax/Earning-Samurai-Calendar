"""미국 회사 GPM — 매출원가를 **회사 고유 항목 이름**으로 내는 곳(워크데이·케이던스·치폴레·캐리어)의 손익계산서를 직접 읽는다.

companyfacts(scrape_fin.py)에는 회사 고유 태그도, 제품/용역으로 쪼갠 칸(축)도 안 실린다. 그래서 10-Q·10-K 마다 SEC 가 그려 둔
손익계산서 화면(R4.htm 따위)을 읽는다 — 태그·이름·축·기간·숫자가 한 표에 다 있다. 어느 줄이 원가인지는 회사마다
data/gp_us_map.json 에 적어 두고(지어내지 않는다) 매출 − 그 줄들의 합으로 구한다.

    python scrape_gp_us.py raw OUT.json     # 후보 회사의 손익계산서 줄을 통째로(원가 줄을 고를 때만). GP_SHARD="0/12"
    python scrape_gp_us.py                  # gp_us_map.json 의 회사 — 새 서류만 읽어 data/gp_us.json 에 쌓는다
"""
import html
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import scrape_seg_edgar as se
import scrape_seg_hist_us as sh
import scrape_seg_sec as ss

HERE = Path(__file__).parent
MAP = HERE / "data" / "gp_us_map.json"
OUT = HERE / "data" / "gp_us.json"
SECS = int(os.environ.get("GP_SECS", "1500"))
STMT = re.compile(r"operations|income|earnings|profit|loss", re.I)
NOT = re.compile(r"parenthetical|cash flow|balance|financial condition|equity|deficit|capital", re.I)
T0 = time.time()


def text(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ").strip()


def parse_r(h):
    """R*.htm → [태그, 이름, 축, {(개월, 종료일): 값}] 목록. 값은 원 단위."""
    m = re.search(r'<table[^>]*class="report".*', h, re.S)
    if not m:
        return []
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S)
    title = text(re.search(r"<th[^>]*>(.*?)</th>", trs[0], re.S).group(1)) if "<th" in trs[0] else ""
    unit = 1e6 if "$ in Millions" in title or "In Millions" in title.split("shares")[0] else 1e3 if "in Thousands" in title else 1
    if re.search(r"(?<!shares )in Millions", title, re.I) and not re.search(r"\$ in Thousands", title, re.I):
        unit = 1e6 if not re.search(r"shares in Millions", title, re.I) or re.search(r"\$\) in Millions|\$ in Millions", title, re.I) else unit
    heads = [t for t in trs[:3] if "<th" in t]
    def ths(t, skip):
        out = []
        for a, b in re.findall(r"<th([^>]*)>(.*?)</th>", t, re.S)[skip:]:
            c = re.search(r'colspan="(\d+)"', a)
            out.append((text(b), int(c.group(1)) if c else 1))
        return out
    if len(heads) < 2:
        return []
    months = []
    for t, c in ths(heads[0], 1):
        k = re.search(r"(\d+) Months? Ended", t)
        months += [int(k.group(1)) if k else None] * c
    cols, at = [], 0
    for t, c in ths(heads[1], 0):
        try:
            d = datetime.strptime(re.sub(r"\[.*", "", t).strip(), "%b. %d, %Y").date().isoformat()
        except ValueError:
            try:
                d = datetime.strptime(t.strip(), "%b %d, %Y").date().isoformat()
            except ValueError:
                d = None
        cols.append((months[at] if at < len(months) else None, d))
        at += c
    rows, axis = [], ""
    for t in trs[len(heads):]:
        a = re.search(r"defref_([^'\"]+)'", t)
        if not a:
            continue
        name = a.group(1)
        lab = re.search(r'<td class="pl[^"]*"[^>]*>(.*?)</td>', t, re.S)
        lab = text(lab.group(1)) if lab else ""
        if "=" in name:
            axis = name
            continue
        vals = {}
        cells = [text(x) for c, x in re.findall(r'<td class="(\w+)[^"]*"[^>]*>(.*?)</td>', t, re.S) if c in ("num", "nump", "text")]
        for (mo, d), v in zip(cols, cells):
            n = re.sub(r"[^\d.()\-]", "", re.sub(r"\[.*?\]", "", v))
            if not mo or not d or not re.search(r"\d", n):
                continue
            neg = n.startswith("(") or n.startswith("-")
            try:
                vals[f"{mo}|{d}"] = (-1 if neg else 1) * float(n.strip("()-")) * unit
            except ValueError:
                continue
        if vals:
            rows.append([name, lab, axis, vals])
    return rows


def grab(url):
    """SEC 가 가끔 502 를 준다 — 세 번까지."""
    for k in range(4):
        try:
            return sh.paced(se.get, url, 60, False)
        except ss.Blocked:
            if k == 3:
                raise
            time.sleep(3 + 5 * k)


def statement(cik, acc):
    """그 서류의 손익계산서 줄. 못 찾으면 []."""
    base = se.FOLDER.format(cik=cik, acc=acc.replace("-", ""))
    x = grab(base + "/FilingSummary.xml")
    if not x:
        return []
    cand = []
    for r in re.findall(r"<Report[ >].*?</Report>", x, re.S):
        f = re.search(r"<HtmlFileName>(R\d+\.htm)</", r)
        n = re.search(r"<LongName>(.*?)</", r, re.S)
        n = html.unescape(n.group(1)) if n else ""
        if f and "Statement" in n and STMT.search(n.split(" - ", 2)[-1]) and not NOT.search(n):
            cand.append((bool(re.search("comprehensive", n, re.I)), int(f.group(1)[1:-4]), f.group(1)))
    for _, _, f in sorted(cand)[:3]:
        rows = parse_r(grab(base + "/" + f) or "")
        if len(rows) >= 6 and any(re.search(r"Revenue|Sales", r[0]) for r in rows):
            return rows
    return []


def raw(out):
    want = json.loads((HERE / "data" / "gp_us_want.json").read_text())
    i, n = map(int, os.environ.get("GP_SHARD", "0/1").split("/"))
    cikmap, got = ss.cik_map(), {}
    for sym in want[i::n]:
        cik = ss.cik_of(cikmap, sym)
        if not cik:
            got[sym] = "no cik"
            continue
        try:
            fl = sh.filings(cik)
            got[sym] = [[rd, form, acc, statement(cik, acc)] for rd, form, acc, _ in fl]
        except Exception as e:          # 한 회사가 막혀도 나머지는 받는다
            got[sym] = f"fail {e}"
        r = got[sym]
        print(sym, r if isinstance(r, str) else f"{len(r)}장 · 읽음 {sum(1 for x in r if x[3])}", flush=True)
    Path(out).write_text(json.dumps(got, separators=(",", ":")))


if __name__ == "__main__":
    if sys.argv[1:2] == ["again"]:          # 갈래 결과를 합치고 끊긴 회사만 다시
        allr = {}
        for f in sys.argv[3:]:
            allr.update(json.loads(Path(f).read_text()))
        (HERE / "data" / "gp_us_want.json").write_text(json.dumps([k for k, v in allr.items() if isinstance(v, str) and v != "no cik"]))
        raw(sys.argv[2])
        allr.update(json.loads(Path(sys.argv[2]).read_text()))
        Path(sys.argv[2]).write_text(json.dumps(allr, separators=(",", ":")))
    elif sys.argv[1:2] == ["raw"]:
        raw(sys.argv[2])
