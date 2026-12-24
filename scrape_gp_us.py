"""미국 회사 GPM — 매출원가를 **회사 고유 항목 이름**으로 내는 곳(워크데이·케이던스·치폴레·캐리어)의 손익계산서를 직접 읽는다.

companyfacts(scrape_fin.py)에는 회사 고유 태그도, 제품/용역으로 쪼갠 칸(축)도 안 실린다. 그래서 10-Q·10-K 마다 SEC 가 그려 둔
손익계산서 화면(R4.htm 따위)을 읽는다 — 태그·이름·축·기간·숫자가 한 표에 다 있다. 어느 줄이 원가인지는 회사마다
data/gp_us_map.json 에 적어 두고(지어내지 않는다) 매출 − 그 줄들의 합으로 구한다.

    python scrape_gp_us.py raw OUT.json WDAY …   # 그 회사의 손익계산서 줄을 통째로(원가 줄을 고를 때만)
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

import gp_rules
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
    # 「USD ($) shares in Thousands」는 주식 수만 천 단위다 — 달러까지 천 배로 읽어 매출이 안 맞던 곳(MSGK · 모나크 · 사가)
    title = re.sub(r"(shares?( data)?|\S+ / shares) in (thousands|millions|billions)", "", title, flags=re.I)
    unit = 1e6 if re.search("in millions", title, re.I) else 1e3 if re.search("in thousands", title, re.I) else 1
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
        k = re.match(r"([A-Z][a-z]{2})\.? (\d{1,2}), (\d{4})", t)      # 날짜 뒤에 단위가 붙는 표가 있다(레드록 「Sep. 30, 2026 USD ($) Casino_Property」)
        d = datetime.strptime(" ".join(k.groups()), "%b %d %Y").date().isoformat() if k else None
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


grab_text = grab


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
            cand.append((bool(re.search("discontinued|details?\\b", n, re.I)), bool(re.search("comprehensive", n, re.I)), int(f.group(1)[1:-4]), f.group(1)))
    for *_, f in sorted(cand)[:3]:
        rows = parse_r(grab(base + "/" + f) or "")
        if len(rows) >= 6 and any(re.search(r"Revenue|Sales", r[0]) for r in rows):
            return rows
    return []


STD = ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
       r"CostOf(GoodsAndServices?|Services|Revenues?|Sales)\w*(Excluding|Exclusive)\w*")
REV = re.compile(r"^(RevenueFrom.*|Revenues|SalesRevenue\w*Net|SalesRevenueNet|RevenuesNetOf.*|HealthCareOrganizationRevenue.*|GrossSales|Regulated(AndUnregulated)?OperatingRevenue|TotalRevenues\w*)$")


def total(rs, rx):
    """그 항목의 값 — 합계 줄이 있으면 그것, 없으면 제품·용역으로 나뉜 칸의 합. 비용을 음수로 다는 회사(캐리어)가 있어 절댓값."""
    hit = [r for r in rs if re.fullmatch(rx, r[0])]
    if not any("Nonrelated" in r[1] for r in hit):       # 「그중 특수관계인 몫」(NCR 아틀레오스)은 이미 들어 있는 금액이다
        hit = [r for r in hit if "RelatedParty" not in r[1]]
    top = [r for r in hit if not r[1]]
    if top:
        return sum(abs(v) for v in {r[0]: r[2] for r in top}.values())
    by = {}
    for n, a, v in hit:
        d = by.setdefault(n, {})          # 같은 칸이 두 번이면 큰 쪽(작은 쪽은 「그중 …몫」)
        d[a] = v if a not in d or abs(v) > abs(d[a]) else d[a]
    return sum(abs(v) for d in by.values() for v in d.values()) if hit else None


def cost_of(rs, alts, rev):
    """매출원가. alts = 회사가 정한 [[항목, 항목…], …] — 한 벌의 항목이 **다 있을 때만** 더한다. 없으면 표준 항목."""
    for parts in alts:
        got = [total(rs, rx) for rx in parts]
        if got and None not in got:
            return sum(got)
    gp = [r[2] for r in rs if r[0] == "GrossProfit" and not r[1]]
    if gp and rev:
        return rev - gp[0]
    for t in STD:
        v = total(rs, t)
        if v:
            return v
    a = total(rs, "CostOfGoodsSold")
    return a + (total(rs, "CostOfServices") or 0) if a else None


def periods(rows, alts, known, rd="", sym=""):
    """한 서류 → {"개월|종료일": [매출, 원가, 그 기간을 처음 낸 서류인가]}. known(종료일, 개월) = 우리가 가진 매출 — 매출 줄이 여럿이면 그것과 맞는 줄."""
    out = {}
    for p in {p for r in rows for p in r[3]}:
        here = [r for r in rows if p in r[3]]
        rs = [(r[0].partition("_")[2], r[2], r[3][p]) for r in here]
        cand = [v for n, a, v in rs if not a and REV.match(n) and v > 0]
        if not cand:
            continue
        mo, end = p.split("|")
        k = known(end, int(mo))
        rev = min(cand, key=lambda v: abs(v - k)) if k else max(cand)
        if k and abs(rev - k) > 0.03 * k:
            rev = max(cand)                   # 화면의 매출이 총매출의 일부인 회사(페이오니아 — 이자 수입을 뺀 값)는 그 표의 총매출로 나눈다
            if not 0.7 * k <= rev <= 1.45 * k:
                continue                      # 그보다 다르면 다른 줄이거나 다른 회사다 — 쓰지 않는다
        if isinstance(alts, dict):            # 원가라는 줄이 없는 업종(철도·석유가스·병원…) — gp_rules.py
            c = gp_rules.cost(sym, alts["r"], [(r[0].partition("_")[2], r[1], r[2], r[3][p]) for r in here], REV)
        else:
            c = cost_of(rs, alts, rev)
        if c is not None and c >= 0:
            out[p] = [rev, c, int(end == rd)]
    return out


def ratios(P, known=lambda e, m: None, trust=False):
    """기간 값들 → {분기 종료일: GPM}. 4분기는 연간 − 3분기 누계(둘 다 있을 때만). trust = 원가 줄이 이미 검산된 회사 — 서류에 그대로 적힌 석 달치는 튀어도 진짜다(코로나 때 유람선·메모리 바닥)."""
    D = [(int(k.split("|")[0]), datetime.strptime(k.split("|")[1], "%Y-%m-%d").date(), v) for k, v in P.items()]
    q, sub = {}, set()                    # sub: 빼서 구한 4분기
    for mo, e, (r, c, o) in D:
        if mo in (2, 3, 4) and r > 0:
            q[e] = 1 - c / r
    for mo, e, (r, c, o) in D:
        if mo not in (12, 9, 10, 6) or any(abs((e - x).days) <= 10 for x in q):
            continue
        for m2, e2, (r2, c2, o2) in D:
            if 2 <= mo - m2 <= 4 and 75 <= (e - e2).days <= 125 and r - r2 > 0.05 * r:
                k = known(e.isoformat(), 3)
                if not (o and o2) and k and abs(r - r2 - k) > 0.03 * k:      # 둘 다 처음 낸 값이면 같은 기준이다. 아니면 연간과 누계가 다른 기준(사업 매각 뒤 다시 쓴 값) — 캐리어 4Q22 가 4% 로 나왔다
                    continue
                q[e] = 1 - (c - c2) / (r - r2)
                sub.add(e)
                break
    # 매출보다 큰 원가의 두 배·음수 원가처럼 말이 안 되는 칸, 앞뒤와 30%p 넘게 동떨어진 칸은 버린다(scrape_fin.py 와 같은 규칙)
    q = {e: v for e, v in q.items() if -1 <= v <= 1}
    es = sorted(q)
    bad = set()

    def season(e):                        # 계절 장사(농구단·가스)는 이웃 분기가 아니라 한 해 앞뒤 같은 분기와 견준다
        return any(abs(abs((e - x).days) - 364) <= 12 and abs(q[x] - q[e]) <= 0.12 for x in es)
    for i, e in enumerate(es):
        nb = sorted(q[x] for x in es[max(0, i - 2):i] + es[i + 1:i + 3])
        if len(nb) >= 2 and abs(q[e] - nb[len(nb) // 2]) > 0.30 and not season(e) and not (trust and e not in sub):
            bad.add(e)
        # 빼서 구한 4분기가 앞뒤 분기 둘 다보다 10%p 넘게 같은 쪽으로 튀면 연말에 분류를 바꾼 것이다(트레데가 4Q18 35%, 앞뒤 15·21%)
        d = [q[e] - q[x] for x in es[max(0, i - 1):i] + es[i + 1:i + 2]]
        if e in sub and len(d) == 2 and min(map(abs, d)) > 0.10 and d[0] * d[1] > 0 and not season(e):
            bad.add(e)
    return {e.isoformat(): round(q[e], 4) for e in es if e not in bad}


def known_rev(sym, fin, intl):
    """(종료일, 개월) → 우리가 가진 그 기간 매출(없으면 None)."""
    pts = {}
    for d in (intl.get("us:" + sym), fin.get(sym)):
        for p in (d or {}).get("points") or []:
            if p.get("end") and p.get("rev") and d.get("freq") == "Q":
                pts[datetime.strptime(p["end"], "%Y-%m-%d").date()] = p["rev"]

    def f(end, mo):
        e = datetime.strptime(end, "%Y-%m-%d").date()
        n, tot = {2: 1, 3: 1, 4: 1, 6: 2, 7: 2, 9: 3, 10: 3, 12: 4}.get(mo, 0), 0
        for i in range(n):
            hit = [v for x, v in pts.items() if abs((e - x).days - 91 * i) <= 17]
            if len(hit) != 1:
                return None
            tot += hit[0]
        return tot or None
    return f


def load_fin():
    from scrape_fin_intl import stocks_of
    return [stocks_of(HERE / "data" / n) for n in ("financials.json", "financials_intl.json")]


# 상장폐지·합병으로 SEC 티커 목록에서 빠진 회사(12/22) — 매출이 우리 것과 맞아야만 쓰므로 번호가 틀리면 그냥 빈칸이 된다
CIK = {"ACVA": 1637873, "ATKR": 1666138, "BLFS": 834365, "BZH": 915840, "CCO": 1334978, "CRNX": 1658247, "HLX": 866829, "LBRDA": 1611983, "LBRDK": 1611983, "LEG": 58492, "PSKY": 2041610, "TALK": 1803901, "WBD": 1437107, "ACA": 1739445, "ALOT": 8146, "BIPC": 1788348, "LAB": 1162194, "MSGS": 1636519, "NATH": 69733, "NWE": 1993004, "QRVO": 1604778, "RAMP": 733269, "RMAX": 1581091, "SLP": 1023459, "TBPH": 1583107, "WEAV": 1609151,
       "VAL": 314808, "SYY": 96021, "ROKU": 1428439, "KVUE": 1944048, "TECH": 842023, "DSGR": 703604, "CBZ": 944148, "MGPI": 835011, "HZO": 1057060,
       "UTZ": 1739566, "ITGR": 1114483, "PCRX": 1396814, "DV": 1819928, "GETY": 1898496, "DOMO": 1505952, "BWMN": 1847590,
       "PLCE": 1041859, "PSNL": 1527753, "LXFR": 1096056, "NCSM": 1692427, "BBBY": 1130713, "GBTG": 1820872, "AREN": 894871,
       "INDV": 1625297, "ISSC": 836690, "SSTI": 1351636}


def main():
    m = json.loads(MAP.read_text(encoding="utf-8"))["stocks"]
    try:
        db = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        db = {}
    if sys.argv[1:]:                          # 몇 종목만: python scrape_gp_us.py WDAY CDNS
        m = {k: v for k, v in m.items() if k in sys.argv[1:]}
    st, cikmap = db.setdefault("stocks", {}), ss.cik_map()
    fin, intl = load_fin()
    n = 0
    for sym, alts in m.items():
        if time.time() - T0 > SECS:
            print("시간이 다 됐다 — 다음에 이어서")
            break
        cik = CIK.get(sym) or ss.cik_of(cikmap, sym)
        if not cik:
            continue
        rec = st.get(sym) or {"q": {}, "p": {}, "last": ""}
        try:
            new = [f for f in sh.filings(cik) if f[3] > rec["last"]]
            known = known_rev(sym, fin, intl)
            for rd, form, acc, filed in new:
                for a, b in periods(statement(cik, acc), alts, known, rd, sym).items():
                    rec["p"].setdefault(a, b)     # 처음 낸 값 — 나중 서류가 다시 쓴 연간과 옛 누계를 섞지 않는다
                rec["last"] = filed
        except Exception as e:                    # noqa: BLE001 — 한 회사가 막혀도 나머지는 간다(읽은 데까지는 남는다)
            print(f"  ! {sym}: {e}")
        if not new:
            continue
        finish(rec, known)
        st[sym] = rec
        n += len(new)
        print(f"  {sym}: 새 서류 {len(new)}장 · 분기 {len(rec['q'])}", flush=True)
    db["note"] = "scrape_gp_us.py — q: 분기 종료일별 GPM, p: 최근 기간의 [매출, 원가](4분기 셈용), last: 읽은 마지막 접수일"
    OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"미국 GPM(고유 항목): 새 서류 {n}장 · {len(st)}곳")


def fill(points, q, over=False):
    """실적 점들(end·rev·gp·gpr)에 이 파일의 GPM 을 gpr 로 — **비어 있는 분기만**(build.py · scrape_fin_intl.write_gp 공용).
    over: 다른 소스의 값이 틀렸거나 기준이 달라(맥도날드 91% = 가맹점 임차비만 원가) 이 파일의 값으로 갈아 끼우는 회사."""
    days = [(datetime.strptime(e, "%Y-%m-%d"), v) for e, v in q.items()]
    if over:
        for p in points:
            p.pop("gp", None)
            p.pop("gpr", None)
    for p in points:
        if p.get("gp") is not None or p.get("gpr") is not None or not p.get("end") or not days:
            continue
        e = datetime.strptime(p["end"], "%Y-%m-%d")
        x, v = min(days, key=lambda t: abs((t[0] - e).days))
        if abs((x - e).days) <= 10:
            p["gpr"] = v


def fill_notes(points, rec):
    """gp_notes_us.json 한 회사의 비율을 빈 분기에(build.load_fin · scrape_fin_intl.write_gp 공용).
    freq H(반기 비율)는 점 사이가 반년인 회사에만, 나머지는 분기 회사에만 — 주기가 바뀐 회사에 반기 값이 분기로 앉지 않게."""
    e = sorted(datetime.strptime(p["end"], "%Y-%m-%d") for p in points if p.get("end"))
    gap = sorted((b - a).days for a, b in zip(e, e[1:]))
    if rec.get("q") and gap and (gap[len(gap) // 2] > 135) == (rec.get("freq") == "H"):
        fill(points, rec["q"])


def finish(rec, known):
    """새 분기 비율을 더하고 기간 값은 최근 두 해만 남긴다."""
    rec["q"] = dict(sorted({**rec["q"], **ratios(rec["p"], known)}.items()))
    ends = sorted(k.split("|")[1] for k in rec["p"])
    if ends:
        cut = f"{int(ends[-1][:4]) - 2}{ends[-1][4:]}"
        rec["p"] = {k: v for k, v in rec["p"].items() if k.split("|")[1] >= cut}


def raw(out, syms):
    cikmap, got = ss.cik_map(), {}
    for sym in syms:
        cik = CIK.get(sym) or ss.cik_of(cikmap, sym)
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
    if sys.argv[1:2] == ["raw"]:
        raw(sys.argv[2], sys.argv[3:])
    else:
        main()
