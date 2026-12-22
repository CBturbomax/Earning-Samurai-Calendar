"""GPM 빈칸을 메울 재료를 **통째로** 모은다(회원님 12/22 "못 채운 곳 전부, 1Q18부터, 일본도"). 규칙은 이 재료를 보고 정한다.

    python tools/gp_raw.py us 2018q2 OUT.json   # SEC 분기 벌크(num·pre·sub) 한 묶음에서 빈칸 있는 회사의 손익계산서 줄
    python tools/gp_raw.py jp 0/12 OUT.json     # JPX 보관소 결산단신 첨부 손익계산서 줄(한 갈래)

대상은 data/gp_want.json {"us": {티커: CIK 또는 0}, "jp": {코드: [빈 분기 종료일]}}. 결과는 임시 가지 gp-raw 에만 남긴다(gp_raw.yml).
"""
import csv
import io
import json
import re
import sys
import time
import zipfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
WANT = json.loads((HERE / "data" / "gp_want.json").read_text(encoding="utf-8"))
csv.field_size_limit(10 ** 9)


def us(q, out):
    import scrape_gp_us as g
    import scrape_seg_sec as ss
    cm = ss.cik_map()
    want = {}
    for s in WANT["us"]:
        c = g.CIK.get(s) or ss.cik_of(cm, s)
        if c:
            want.setdefault(str(c), []).append(s)
    print("대상", len(WANT["us"]), "CIK", len(want), "번호 없음", [s for s in WANT["us"] if not any(s in v for v in want.values())][:80])
    blob = ss.fetch(ss.BULK.format(q=q), timeout=600)
    if not blob:
        print("묶음이 아직 없다", q)
        Path(out).write_text("{}")
        return
    z = zipfile.ZipFile(io.BytesIO(blob))

    def rows(n):
        return csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)
    subs = {r["adsh"]: r for r in rows("sub.txt") if r["cik"] in want and r["form"] in ("10-Q", "10-K", "10-KT", "10-QT", "20-F", "6-K", "40-F", "S-1", "S-1/A", "424B4", "10-12B", "10-12B/A")}
    lines = {}
    for r in rows("pre.txt"):
        if r["adsh"] in subs and r["stmt"] in ("IS", "CI") and r["inpth"] == "0":
            d = lines.setdefault(r["adsh"], {}).setdefault(r["stmt"], {})
            d.setdefault(r["tag"], [int(r["line"]), r["plabel"][:90]])
    for a, d in list(lines.items()):
        lines[a] = d.get("IS") or d.get("CI")
    vals = {}
    for r in rows("num.txt"):
        a = r["adsh"]
        if a not in lines or r["tag"] not in lines[a] or r["coreg"] or r["qtrs"] not in ("1", "2", "3", "4") or not r["value"]:
            continue
        s = subs[a]
        if s["form"].startswith("10-") and r["ddate"] < s["period"][:4] + "0101" and r["ddate"][4:6] not in (s["period"][4:6], f"{int(s['period'][4:6]) % 12 + 1:02d}", f"{(int(s['period'][4:6]) - 2) % 12 + 1:02d}"):
            continue
        seg = r.get("segments") or ""
        if seg.count("=") > 1:
            continue
        vals.setdefault(a, {}).setdefault((r["tag"], seg), {})[f"{r['qtrs']}|{r['ddate']}"] = [float(r["value"]), r["uom"]]
    res = {}
    for a, v in vals.items():
        s = subs[a]
        rs = [[t, lines[a][t][1], seg, {p: (x[0] if x[1] == "USD" else x) for p, x in d.items() if x[1] != "shares" and "/" not in x[1]}, lines[a][t][0]]
              for (t, seg), d in v.items()]
        rs = sorted((r for r in rs if r[3]), key=lambda r: r[4])
        for sym in want[s["cik"]]:
            res.setdefault(sym, []).append([s["form"], s["period"], s["filed"], a, s["sic"], rs])
    Path(out).write_text(json.dumps(res, separators=(",", ":")))
    print(q, "서류", len(subs), "회사", len(res))


CTX = re.compile(r"^(Current|Prior1|)(YTD|Year|Interim|AccumulatedQ[1-4])Duration(_NonConsolidatedMember|_ConsolidatedMember)?$")


def pl_rows(blob):
    """결산단신 zip → {'시작/종료|C 또는 N': {항목: 값}} — 첨부의 기간 값 중 회원사·부문 축이 없는 것 전부(현금흐름 장은 뺀다)."""
    import scrape_fin_jp as F
    z = zipfile.ZipFile(io.BytesIO(blob))
    docs = {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()
            if n.lower().endswith(("ixbrl.htm", ".xbrl")) and "Attachment" in n}
    per = {}
    for t in docs.values():
        for cid, body in F.CTX_RE.findall(t):
            d = {k.lower(): v for k, v in F.DATE_TAG.findall(body)}
            if d.get("startdate") and d.get("enddate"):
                per.setdefault(cid, d["startdate"] + "/" + d["enddate"])
    out = {}
    for n, t in docs.items():
        if re.search(r"(qccf|accf|accs|cf\d\d|qncf|ancf|[a-z]cf)\d*-", n.rsplit("/", 1)[-1]):
            continue
        for attrs, inner in F.IX_FACT.findall(F.IX_EMPTY.sub("", t)):
            a = dict(F.IX_ATTR.findall(attrs))
            cid = a.get("contextRef") or ""
            m = CTX.match(cid)
            if not m or cid not in per or a.get("xsi:nil") == "true" or "ecimal" in (a.get("unitRef") or "") or "Shares" in (a.get("unitRef") or ""):
                continue
            dg = re.sub(r"[^\d.-]", "", F.TAGS.sub("", inner))
            if not re.fullmatch(r"-?\d+(\.\d+)?", dg or ""):
                continue
            v = float(dg) * 10 ** int(a.get("scale") or 0) * (-1 if a.get("sign") == "-" else 1)
            name = (a.get("name") or "").rsplit(":", 1)[-1]
            out.setdefault(per[cid] + ("|N" if m.group(3) == "_NonConsolidatedMember" else "|C"), {}).setdefault(name, v)
    return out


MONEY = r"[△▲\-－(（]?\s?\d[\d,]*[)）]?"
PDF_LINE = re.compile(r"売上|営業収益|収益|収入|原価|総利益|総損益|費|営業利益|営業損|Cost|Revenue|Sales|Gross|sales")


def pdf_rows(pdf):
    """손익계산서 쪽의 글 줄(숫자가 둘 이상 달린 줄만) — 태그가 없는 공시(미국기준·옛 국제기준)용. 규칙은 나중에 정한다."""
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf)
        f.flush()
        t = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", f.name, "-"], capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
    pages = []
    for i, pg in enumerate(t.split("\f")):
        s = re.sub(r"\s+", "", pg)
        if not re.search(r"損益計算書|純損益計算書|StatementsofIncome", s, re.I) or not re.search(r"原価|営業費用|費用合計|Cost", s):
            continue
        ls = [re.sub(r"[ \u3000]{2,}", "  ", x).strip()[:170] for x in pg.split("\n")]
        ls = [x for x in ls if len(re.findall(r"\d{1,3}(?:,\d{3})+|\b\d{1,3}\b", x)) >= 1 or re.search(r"単位|年|計算書", x)]
        pages.append([i + 1, ls[:60]])
        if len(pages) >= 4:
            break
    return pages


def jp(shard, out):
    import scrape_fin_jp as F
    import scrape_geo_jp as G
    i, n = map(int, shard.split("/"))
    codes = sorted(WANT["jp"])[i::n]
    t0, res = time.time(), {}
    for c in codes:
        if time.time() - t0 > 19000:
            print("시간 끝 — 남은 회사", len(codes) - len(res))
            break
        md = [date.fromisoformat(e) for e in WANT["jp"][c]]
        rec = res.setdefault(c, {"x": {}, "pdf": [], "n": 0, "bad": 0})
        try:
            items = listing(G, c)
        except Exception as e:                                     # noqa: BLE001
            rec["err"] = repr(e)[:100]
            continue
        for it in items:
            tt = it.get("title") or ""
            if not F.TANSHIN.search(tt) or F.NOT_TANSHIN.search(tt):
                continue
            p = date.fromisoformat(it["pubdate"][:10])
            if not any(15 <= (p - e).days <= 110 or 15 <= (p - e).days - 91 <= 110 or 15 <= (p - e).days + 91 <= 110 for e in md):
                continue
            rec["n"] += 1
            fn = (it.get("url_xbrl") or "").rsplit("/", 1)[-1]
            rows, spans = {}, []
            if fn:
                blob = get(G, f"https://www2.jpx.co.jp/disc/{c}0/{fn}") or get(G, "https://www.release.tdnet.info/inbs/" + fn)
                try:
                    rows = pl_rows(blob) if blob else {}
                    spans = sorted({"/".join(k) for k in G.spans_of(F.read_summary(blob))}) if blob else []
                except Exception as e:                             # noqa: BLE001
                    rec["bad"] += 1
            for k, v in rows.items():
                old = rec["x"].setdefault(k, {})
                for t, x in v.items():
                    old.setdefault(t, x)
            if not any(len(v) >= 4 for v in rows.values()):         # 손익계산서 태그가 없다 → PDF
                pn = it.get("pdf_name") or (fn.replace("0812", "1401", 1).replace(".zip", ".pdf") if fn.startswith("0812") else "")
                pdf = get(G, f"https://www2.jpx.co.jp/disc/{c}0/{pn}") if pn.endswith(".pdf") else None
                try:
                    pg = pdf_rows(pdf) if pdf else []
                except Exception:                                  # noqa: BLE001
                    pg = []
                rec["pdf"].append([it["pubdate"][:10], tt[:60], spans, pg])
        print(c, rec["n"], "장 · 기간", len(rec["x"]), "· PDF", len(rec["pdf"]), "읽음", sum(bool(x[3]) for x in rec["pdf"]), flush=True)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


def fpi(shard, out):
    """외국 회사(6-K 보도자료) — 표 안에 **우리가 가진 그 분기 매출과 같은 칸**이 있고 원가·총이익 줄이 있는 표만 통째로 담는다."""
    from datetime import timedelta
    import pr_table as T
    import scrape_gp_us as g
    import scrape_seg_edgar as se
    import scrape_seg_hist_us as sh
    import scrape_seg_sec as ss
    i, n = map(int, shard.split("/"))
    cm, res, t0 = ss.cik_map(), {}, time.time()
    for s in sorted(WANT["fpi"])[i::n]:
        if time.time() - t0 > 19000:
            print("시간 끝")
            break
        c = g.CIK.get(s) or ss.cik_of(cm, s)
        rec = res.setdefault(s, {})
        if not c:
            print(s, "번호 없음")
            continue
        try:
            j = json.loads(g.grab_text(sh.SUBS.format(cik=c)) or "{}")
            bl = [j["filings"]["recent"]] + [json.loads(g.grab_text(sh.SUBS_OLD.format(name=f["name"])) or "{}")
                                              for f in j["filings"].get("files") or [] if f["filingTo"] >= "2018-04-01"]
        except Exception as e:                                     # noqa: BLE001
            print(s, "목록 실패", repr(e)[:80])
            continue
        fl = sorted({(b["filingDate"][x], b["accessionNumber"][x], b["form"][x]) for b in bl for x in range(len(b.get("form") or []))
                     if b["form"][x] in ("6-K", "8-K", "6-K/A", "F-1", "F-1/A", "424B4", "424B1", "S-1", "S-1/A", "10-12B/A", "10-12B", "F-4", "S-4/A") and b["filingDate"][x] >= "2018-04-01"})
        need = {date.fromisoformat(e): r for e, r in WANT["fpi"][s].items()}
        left, seen, nd = set(need), {}, 0
        for e in sorted(need):
            if e not in left:
                continue
            for off in (0, 365, 730):                                   # 그 분기 발표 → 한 해 뒤 발표의 전년 칸 → 상장 서류의 분기 표
                near = [f for f in fl if 10 <= (date.fromisoformat(f[0]) - e).days - off <= 125]
                near = [f for f in near if f[2] in ("6-K", "8-K", "6-K/A")][:30] + [f for f in near if f[2] not in ("6-K", "8-K", "6-K/A")][-2:]
                for fd, acc, form in near:
                    if e not in left or acc in seen:
                        continue
                    seen[acc] = 1
                    base = se.FOLDER.format(cik=c, acc=acc.replace("-", ""))
                    try:
                        it = json.loads(g.grab_text(base + "/index.json") or "{}").get("directory", {}).get("item", [])
                        docs = sorted((x for x in it if re.search(r"\.html?$", x["name"], re.I) and "index" not in x["name"] and int(x.get("size") or 0) > 25000),
                                      key=lambda x: -int(x["size"]))[:3]
                        for x in docs:
                            nd += 1
                            for tb in T.tables(g.grab_text(base + "/" + x["name"]) or ""):
                                rows = [T.row_split(r) for r in tb]
                                if len(rows) < 5 or not any(re.search(r"cost|gross|expense", a, re.I) for a, _ in rows):
                                    continue
                                for q in list(need):
                                    for sc in (1, 1e3, 1e6, 1e9, 1e8):
                                        m = [(a, k, v) for a, vs in rows if re.search(r'revenue|sales|turnover|income from|total', a, re.I) for k, v in enumerate(vs) if abs(v) > 20 and abs(v * sc / need[q] - 1) < 0.003]
                                        if m:
                                            rec.setdefault(q.isoformat(), []).append([fd, x["name"], sc, [y[:2] for y in m][:4],
                                                                                      [[a[:80], vs[:8]] for a, vs in rows if vs][:45]])
                                            if any(re.search(r"cost of|gross (profit|margin|income)", a, re.I) for a, _ in rows):
                                                left.discard(q)
                                            break
                    except Exception as ex:                        # noqa: BLE001
                        print("  !", s, acc, repr(ex)[:80])
        for q in rec:
            rec[q] = rec[q][:4]
        print(s, "분기", len(need), "찾음", len(rec), "문서", nd, flush=True)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


def get(G, url):
    try:
        return G.get(url, timeout=60)
    except Exception:                                              # noqa: BLE001
        return None


def listing(G, c):
    for k in range(4):
        try:
            its = G.listing(c)
            if its:
                return its
        except Exception:                                          # noqa: BLE001
            pass
        time.sleep(5 * (k + 1))
    raise RuntimeError("목록을 못 받았다")


if __name__ == "__main__":
    {"us": us, "jp": jp, "fpi": fpi}[sys.argv[1]](*sys.argv[2:4])
