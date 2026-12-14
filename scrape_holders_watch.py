# -*- coding: utf-8 -*-
"""주요 주주 표(data/holders.json)의 **바뀐 회사 찾기** — 코드만, AI 없음. → data/holders_watch.json

holders.json 은 세션에서 손으로 뜬 스냅샷이다(의도 docs/intent/shareholders.md). 새 공시가 나오면 그 회사만
ai_holders.py 가 다시 정리한다. 여기서는 **원자료를 받아 두고 '지난번에 없던 공시'가 생겼는지만** 본다.

  일본  edinetdb.jp(X-API-Key=EDINETDB_KEY)
          /v1/companies/{E코드}/shareholders        5% 대량보유 보고(doc_id 마다 filer_name·total_holding_ratio)
          /v1/companies/{E코드}/major-shareholders  有報 大株主(fiscal_year·rank·holder_name·ratio_pct)
        **무료 100건/일을 segments_edinet.yml 과 같이 쓴다.** 그쪽은 하루 90건을 늘 다 쓴다(12/11~13 실측 90·90·90,
        대기줄이 안 빈다). 그래서 여기는 한 실행 HOLDERS_EDB_PER_RUN(기본 30)건만, 주 2회만 쓴다 — 겹치는 날 그쪽이
        20건쯤 덜 받는다(429 면 둘 다 받은 데까지 저장하고 멈춘다). 대주주 표(有報, 연 1회)는 MAJOR_DAYS 마다만
        다시 받아 한 회사에 보통 1건. 가장 오래 확인 안 한 회사부터 돌아간다.
  미국  www.sec.gov browse-edgar(atom) — 최신 DEF 14A(없으면 20-F) 접수번호, 13D/13G 새 접수번호.
        새 13D/13G 는 primary_doc.xml 에서 보고자·지분율을 읽어 둔다(2024-12 뒤 13D/G 는 XML 서식이다).
  한국  OpenDART(DART_KEY 있을 때만) — 최대주주 현황(hyslrSttus)·임원 현황(exctvSttus)·5% 대량보유(majorstock).

**첫 확인은 기준선이다.** 지금 표는 12/13 에 손으로 떴으므로(HAND), 처음 보는 회사는 그 뒤에 낸 공시가 있을 때만 changed.

    python scrape_holders_watch.py            # 세 시장 다
    python scrape_holders_watch.py us         # 한 시장만 (jp|us|kr)
    python scrape_holders_watch.py us:AAPL    # 몇 회사만(찍어 보기)
"""
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "data" / "holders.json"
OUT = HERE / "data" / "holders_watch.json"
VER = 1
HAND = os.environ.get("HOLDERS_HAND", "2026-12-13")      # 손으로 뜬 날 — 처음 보는 회사는 이 뒤 공시만 '새것'
SECS = int(os.environ.get("HOLDERS_SECS", "1200"))       # 한 실행 시간 예산(초) — 넘으면 받은 데까지 저장
EDB_PER_RUN = int(os.environ.get("HOLDERS_EDB_PER_RUN", "30"))
MAJOR_DAYS = int(os.environ.get("HOLDERS_MAJOR_DAYS", "90"))
US_PER_RUN = int(os.environ.get("HOLDERS_US_PER_RUN", "700"))
KR_PER_RUN = int(os.environ.get("HOLDERS_KR_PER_RUN", "100"))
BIG5_DAYS = 1830                                          # 5% 보고는 5년치에서 제출자별 가장 최근 것
SEC_UA = os.environ.get("SEC_UA", "Earning Samurai Calendar (cbpark@wisdomasset.co.kr)")
DART_KEY = os.environ.get("DART_KEY", "")
DART = "https://opendart.fss.or.kr/api"
T0 = time.time()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def out_of_time():
    return time.time() - T0 > SECS


def http(url, headers=None, timeout=40):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def mark(rec, why):
    """changed 표시 — 까닭을 쌓는다(ai_holders 가 읽고 지운다)."""
    rec["changed"] = True
    rec.setdefault("why", [])
    if why not in rec["why"]:
        rec["why"].append(why)
    rec["since"] = rec.get("since") or date.today().isoformat()


# ───────────────────────── 일본 (edinetdb) ─────────────────────────
class Stop(Exception):
    """오늘은 여기까지 — 키 거부·한도."""


def edb(ecode, what):
    import scrape_seg_jp_edinetdb as sj
    try:
        body = sj.get(f"{sj.BASE}/companies/{ecode}/{what}", key=True)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        if e.code in (401, 403):
            raise Stop(f"키 거부 HTTP {e.code} — EDINETDB_KEY 를 확인할 것")
        if e.code == 429:
            raise Stop("오늘 한도를 다 썼다(segments_edinet.yml 과 같이 쓴다)")
        if e.code == 503:
            return "later"
        raise
    j = json.loads(body)
    data = j.get("data") if isinstance(j, dict) else j
    meta = j.get("meta") if isinstance(j, dict) else None
    if isinstance(meta, dict) and (meta.get("next") or meta.get("has_more")):
        print(f"    ! {ecode} {what}: 응답이 잘린 낌새(meta={meta}) — 파서를 손봐야 한다", file=sys.stderr)
    return data or []


def num(x):
    try:
        return round(float(x), 2)
    except (TypeError, ValueError):
        return None


def big5_of(rows):
    """5% 보고 행들 → (제출자별 가장 최근 보고 목록, 모든 doc_id). 같은 서류에 공동보유자가 여럿이면 합계(total) 하나다."""
    docs = {}
    for r in rows or []:
        doc = r.get("doc_id")
        if not doc:
            continue
        d = docs.setdefault(doc, {"doc": doc, "f": (r.get("filer_name") or "").strip(),
                                  "r": num(r.get("total_holding_ratio")),
                                  "dt": (r.get("submit_date_time") or "")[:10],
                                  "corr": bool(r.get("is_correction")), "h": []})
        h = (r.get("holder_name") or "").strip()
        if h and h not in d["h"] and len(d["h"]) < 6:
            d["h"].append(h)
        if d["r"] is None:
            d["r"] = num(r.get("total_holding_ratio"))
    cut = (date.today() - timedelta(days=BIG5_DAYS)).isoformat()
    latest = {}
    for d in sorted(docs.values(), key=lambda x: (x["dt"], x["doc"])):
        if d["dt"] >= cut and d["f"]:
            latest[d["f"]] = d                       # 뒤엣것(최근·정정)이 앞엣것을 덮는다
    big5 = sorted(latest.values(), key=lambda x: -(x["r"] or 0))
    return big5, {d["doc"]: d["dt"] for d in docs.values()}


def major_of(rows):
    """有報 大株主 행들 → 가장 최근 회계연도 표."""
    rows = [r for r in rows or [] if r.get("holder_name")]
    if not rows:
        return None
    fy = max(str(r.get("fiscal_year") or "") for r in rows)
    sel = sorted((r for r in rows if str(r.get("fiscal_year") or "") == fy), key=lambda r: (r.get("rank") or 99))
    return {"fy": fy, "rows": [{"rank": r.get("rank"), "n": r.get("holder_name"), "t": r.get("holder_type"),
                                "p": num(r.get("ratio_pct"))} for r in sel]}


def watch_jp(keys, co):
    import scrape_seg_jp_edinetdb as sj
    if not sj.KEY:
        print("일본: EDINETDB_KEY 없음 — 일본은 건너뜀")
        return
    try:
        emap = sj.ecode_map()
    except Exception as e:                                         # noqa: BLE001
        print(f"일본: EDINET 코드리스트 실패({type(e).__name__}: {e}) — 일본은 건너뜀")
        return
    order = sorted(keys, key=lambda k: (co.get(k, {}).get("checked") or ""))
    used = got = nochg = 0
    today = date.today()
    for k in order:
        if out_of_time() or used >= EDB_PER_RUN:
            break
        rec = co.setdefault(k, {})
        e = emap.get(k[3:])
        if not e:
            rec["checked"], rec["err"] = now_iso(), "EDINET 코드 없음"
            continue
        j = rec.setdefault("jp", {})
        need_major = (not j.get("major_ts")
                      or j["major_ts"] < (today - timedelta(days=MAJOR_DAYS)).isoformat())
        if used + 1 + need_major > EDB_PER_RUN:
            break
        try:
            sh = edb(e, "shareholders"); used += 1
            mj = None
            if need_major:
                time.sleep(0.25)
                mj = edb(e, "major-shareholders"); used += 1
        except Stop as s:
            print(f"  일본 멈춤: {s}", file=sys.stderr)
            break
        except Exception as x:                                     # noqa: BLE001
            print(f"    {k} 실패({type(x).__name__}) — 다음에 다시")
            continue
        if sh == "later" or mj == "later":
            print(f"    {k}: 서버가 준비 중(503) — 다음에 다시")
            continue
        first = "seen" not in j
        j["e"] = e
        if sh is not None:
            big5, docs = big5_of(sh)
            new = [d for d in docs if d not in (j.get("seen") or {})]
            if first:
                new = [d for d in new if docs[d] > HAND]
            j["big5"], j["seen"] = big5, docs
            if new:
                mark(rec, f"5% 보고 새것 {len(new)}건")
        else:
            j.setdefault("seen", {})
        if need_major:
            m = major_of(mj) if mj else None
            j["major_ts"] = today.isoformat()
            if m:
                old = (j.get("major") or {}).get("fy")
                if old and m["fy"] > old:
                    mark(rec, f"大株主 표 새 연도 {m['fy']}")
                j["major"] = m
        rec["checked"] = now_iso()
        rec.pop("err", None)
        got += 1
        nochg += not rec.get("changed")
        time.sleep(0.25)
    print(f"일본: {got}곳 확인(edinetdb {used}건 / 한 실행 {EDB_PER_RUN}) · 아직 확인 안 한 곳 "
          f"{sum(1 for k in keys if not co.get(k, {}).get('checked'))}")


# ───────────────────────── 미국 (www.sec.gov) ─────────────────────────
ATOM = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type={t}"
        "&dateb=&owner=include&count={n}&output=atom")
SCHED = re.compile(r"^(SC 13[DG]|SCHEDULE 13[DG])(/A)?$")


def sec(url, timeout=40):
    time.sleep(0.15)                                  # SEC 는 초당 10건 — 넉넉히 아래로
    return http(url, {"User-Agent": SEC_UA, "Accept-Encoding": "identity"}, timeout)


def sec_ciks():
    cache = HERE / ".cache" / "sec_tickers.json"
    try:
        if time.time() - cache.stat().st_mtime > 12 * 3600:
            raise OSError
        return json.loads(cache.read_text())
    except (OSError, ValueError):
        tk = json.loads(sec("https://www.sec.gov/files/company_tickers.json", 60))
        ciks = {v["ticker"].upper(): v["cik_str"] for v in tk.values()}
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(json.dumps(ciks))
        return ciks


def atom(cik, t, n):
    """browse-edgar atom → [{form, acc, date, href}] (최근 순)."""
    body = sec(ATOM.format(cik=cik, t=urllib.parse.quote_plus(t), n=n)).decode("latin-1")
    out = []
    for ent in re.findall(r"<entry>(.*?)</entry>", body, re.S):
        g = lambda tag: html.unescape((re.search(rf"<{tag}>(.*?)</{tag}>", ent, re.S) or [None, ""])[1].strip())
        if g("accession-number"):
            out.append({"form": g("filing-type"), "acc": g("accession-number"), "date": g("filing-date"),
                        "href": g("filing-href")})
    return out


def sched_detail(cik, acc):
    """새 13D/13G 의 보고자·지분율 — primary_doc.xml(2024-12 뒤 서식). 옛 HTML 서식이면 빈 값(AI 단계가 본문을 읽는다)."""
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    try:
        x = sec(base + "/primary_doc.xml").decode("utf-8", "replace")
    except Exception:                                                # noqa: BLE001
        return {}
    who = [html.unescape(w.strip()) for w in re.findall(r"<(?:\w+:)?reportingPersonName>(.*?)</", x, re.S)]
    pct = [num(p) for p in re.findall(r"<(?:\w+:)?(?:classPercent|percentOfClass)>\s*([\d.]+)\s*</", x)]
    asof = re.search(r"<(?:\w+:)?(?:eventDateRequiresFilingThisStatement|dateOfEvent)>(.*?)</", x)
    out = {}
    if who:
        out["who"] = who[0][:80]
    if pct:
        out["pct"] = pct[0]
    if asof:
        out["ev"] = asof.group(1).strip()
    return out


def watch_us(keys, co):
    try:
        ciks = sec_ciks()
    except Exception as e:                                           # noqa: BLE001
        print(f"미국: SEC 티커 목록 실패({e}) — 미국은 건너뜀")
        return
    order = sorted(keys, key=lambda k: (co.get(k, {}).get("checked") or ""))[:US_PER_RUN]
    got = fails = 0
    for k in order:
        if out_of_time():
            print("  미국: 시간이 다 됐다 — 다음 실행에서 이어서")
            break
        sym = k[3:].upper()
        cik = ciks.get(sym) or ciks.get(sym.replace(".", "-")) or ciks.get(sym.replace("-", "."))
        rec = co.setdefault(k, {})
        if not cik:
            rec["checked"], rec["err"] = now_iso(), "SEC CIK 없음"
            continue
        u = rec.setdefault("us", {})
        first = "proxy" not in u
        try:
            px = [f for f in atom(cik, "DEF 14A", 10) if f["form"] == "DEF 14A"]
            if not px:
                px = [f for f in atom(cik, "20-F", 10) if f["form"] in ("20-F", "20-F/A")]
            sc = [f for f in atom(cik, "SC", 40) if SCHED.match(f["form"])]   # 'SC' 앞글자 — SC 13G 와 SCHEDULE 13G 를 함께, 최근 순
        except Exception as e:                                       # noqa: BLE001
            fails += 1
            print(f"    {k} 실패({type(e).__name__}: {str(e)[:80]}) — 다음에 다시")
            if fails >= 8:
                print("  미국: 연달아 실패 — 여기서 멈춘다", file=sys.stderr)
                break
            continue
        u["cik"] = cik
        if px:
            p = px[0]
            old = (u.get("proxy") or {}).get("acc")
            if (old and p["acc"] != old) or (first and p["date"] > HAND):
                mark(rec, f"{p['form']} 새것 {p['date']}")
            u["proxy"] = p
        else:
            u.setdefault("proxy", None)
        seen = set(u.get("seen13") or [])
        lst = {f["acc"]: f for f in sc}
        new = [f for f in lst.values() if f["acc"] not in seen and (not first or f["date"] > HAND)]
        keep = {s["acc"]: s for s in (u.get("sched") or [])}
        for f in sorted(new, key=lambda f: f["date"]):
            keep[f["acc"]] = {"acc": f["acc"], "form": f["form"], "date": f["date"], **sched_detail(cik, f["acc"])}
        if new:
            mark(rec, f"13D/13G 새것 {len(new)}건")
        u["sched"] = sorted(keep.values(), key=lambda s: s["date"], reverse=True)[:15]
        u["seen13"] = sorted(seen | set(lst))[-120:]
        rec["checked"] = now_iso()
        rec.pop("err", None)
        got += 1
    print(f"미국: {got}곳 확인 · 실패 {fails}")


# ───────────────────────── 한국 (OpenDART) ─────────────────────────
class DartStop(Exception):
    pass


def dart(api, **params):
    q = urllib.parse.urlencode({"crtfc_key": DART_KEY, **params})
    j = json.loads(http(f"{DART}/{api}.json?{q}", {"User-Agent": "Mozilla/5.0"}))
    st = j.get("status")
    if st == "000":
        return j.get("list") or []
    if st == "013":
        return []                                    # 자료 없음
    if st in ("010", "011", "012", "020", "021", "901"):
        raise DartStop(f"{st} {j.get('message')}")
    raise RuntimeError(f"{api} {st} {j.get('message')}")


def dart_corps():
    blob = http(f"{DART}/corpCode.xml?crtfc_key={DART_KEY}", {"User-Agent": "Mozilla/5.0"}, 90)
    z = zipfile.ZipFile(io.BytesIO(blob))
    x = z.read(z.namelist()[0]).decode("utf-8", "replace")
    out = {}
    for blk in re.findall(r"<list>(.*?)</list>", x, re.S):
        sc = re.search(r"<stock_code>\s*(\w+)\s*</stock_code>", blk)
        cc = re.search(r"<corp_code>\s*(\d+)\s*</corp_code>", blk)
        if sc and cc:
            out[sc.group(1)] = cc.group(1)
    return out


def periods(today=None):
    """정기보고서 차례 — 제출 기한이 지난 것만, 최근 순: (사업연도, 보고서코드)."""
    t = today or date.today()
    c = []
    for y in (t.year, t.year - 1, t.year - 2):
        c += [(f"{y + 1}-03-31", y, "11011"), (f"{y}-11-14", y, "11014"),
              (f"{y}-08-14", y, "11012"), (f"{y}-05-15", y, "11013")]
    return [(y, r) for due, y, r in sorted(c, reverse=True) if due <= t.isoformat()]


def watch_kr(keys, co):
    if not DART_KEY:
        print("한국: DART_KEY 없음 — 한국은 건너뜀")
        return
    try:
        corps = dart_corps()
    except Exception as e:                                           # noqa: BLE001
        print(f"한국: DART 회사코드 목록 실패({type(e).__name__}: {e}) — 한국은 건너뜀")
        return
    order = sorted(keys, key=lambda k: (co.get(k, {}).get("checked") or ""))[:KR_PER_RUN]
    got = 0
    for k in order:
        if out_of_time():
            break
        rec = co.setdefault(k, {})
        cc = corps.get(k[3:])
        if not cc:
            rec["checked"], rec["err"] = now_iso(), "DART 회사코드 없음"
            continue
        kr = rec.setdefault("kr", {})
        first = "hyslr" not in kr
        try:
            ms = dart("majorstock", corp_code=cc)
            hy, per = [], None
            for y, r in periods()[:4]:
                hy = dart("hyslrSttus", corp_code=cc, bsns_year=str(y), reprt_code=r)
                if hy:
                    per = (y, r)
                    break
            old_rc = (kr.get("hyslr") or {}).get("rcept_no")
            rc = hy[0].get("rcept_no") if hy else None
            ex = None
            if per and (rc != old_rc or not kr.get("exctv")):
                ex = dart("exctvSttus", corp_code=cc, bsns_year=str(per[0]), reprt_code=per[1])
        except DartStop as s:
            print(f"  한국 멈춤: {s}", file=sys.stderr)
            break
        except Exception as e:                                       # noqa: BLE001
            print(f"    {k} 실패({type(e).__name__}: {str(e)[:80]}) — 다음에 다시")
            continue
        kr["cc"] = cc
        if hy:
            if (old_rc and rc != old_rc) or (first and (rc or "")[:8] > HAND.replace("-", "")):
                mark(rec, f"최대주주 현황 새 보고서 {rc}")
            kr["hyslr"] = {"rcept_no": rc, "y": per[0], "r": per[1], "rows": [
                {f: x.get(f) for f in ("nm", "relate", "stock_knd", "bsis_posesn_stock_co", "bsis_posesn_stock_qota_rt",
                                       "trmend_posesn_stock_co", "trmend_posesn_stock_qota_rt", "stlm_dt", "rm")}
                for x in hy]}
        if ex is not None:
            kr["exctv"] = [{f: x.get(f) for f in ("nm", "ofcps", "rgist_exctv_at", "fte_at", "chrg_job",
                                                    "mxmm_shrholdr_relate")} for x in ex][:60]
        seen = set(kr.get("seen5") or [])
        cut = (date.today() - timedelta(days=BIG5_DAYS)).strftime("%Y-%m-%d")
        new = [m for m in ms if m.get("rcept_no") not in seen
               and (not first or (m.get("rcept_dt") or "") > HAND)]
        if new:
            mark(rec, f"5% 대량보유 새것 {len(new)}건")
        latest = {}
        for m in sorted(ms, key=lambda m: (m.get("rcept_dt") or "", m.get("rcept_no") or "")):
            if (m.get("rcept_dt") or "") >= cut:
                latest[m.get("repror")] = {f: m.get(f) for f in ("rcept_no", "rcept_dt", "repror", "report_tp", "stkrt",
                                                                 "stkrt_irds", "stkqy", "report_resn")}
        kr["big5"] = sorted(latest.values(), key=lambda m: -(num(m.get("stkrt")) or 0))
        kr["seen5"] = sorted(seen | {m.get("rcept_no") for m in ms if m.get("rcept_no")})[-200:]
        rec["checked"] = now_iso()
        rec.pop("err", None)
        got += 1
        time.sleep(0.2)
    print(f"한국: {got}곳 확인")


def main():
    args = sys.argv[1:]
    mkts = [a for a in args if a in ("jp", "us", "kr")] or ["us", "kr", "jp"]
    only = {a for a in args if ":" in a}
    src = load(SRC, {}).get("co") or {}
    w = load(OUT, {})
    if w.get("v") != VER:
        w = {"v": VER, "co": {}}
    co = w["co"]
    for m in mkts:
        keys = [k for k in src if k.startswith(m + ":") and (not only or k in only)]
        if not keys:
            continue
        {"jp": watch_jp, "us": watch_us, "kr": watch_kr}[m](keys, co)
    w["note"] = ("주요 주주 표의 바뀐 회사 찾기(scrape_holders_watch.py, AI 없음). co[key].changed=true 면 ai_holders.py 가 "
                 "다시 정리하고 지운다. jp=edinetdb 원자료(big5=5% 보고 제출자별 최근, major=有報 大株主), "
                 "us=EDGAR 접수번호(proxy=DEF 14A/20-F, sched=13D/13G), kr=OpenDART.")
    w["updated"] = now_iso()
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(w, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT)
    ch = [k for k, v in co.items() if v.get("changed")]
    print(f"바뀐 회사(AI 대기) {len(ch)}곳: {' '.join(sorted(ch)[:30])}{' …' if len(ch) > 30 else ''}")


if __name__ == "__main__":
    main()
