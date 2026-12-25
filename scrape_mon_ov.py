# -*- coding: utf-8 -*-
"""일본 월매출 — **해외 매출을 따로 내는 회사**의 해외·국내 전년동월비를 모은다.

국내 매출이 부진해도 해외가 좋을 수 있는데, 월매출 화면은 회사마다 줄 하나(전사 또는 국내)만 실었다. 월차를 내는 회사의
자료 563건을 훑어(12/25) 해외 **매출**이 매달 적히는 곳만 추렸다 — 점포 수만 내는 곳(토리돌·스시로·닛토리·요시노야 등)은 뺐다.

  TDnet 첨부   목록은 data/monthly_jp.json(fresh.yml), 옛 공시는 JPX 보관소(scrape_mon_hist 와 같은 길, 2024-01 부터)
  회사 IR      와코루(PDF)·세븐&아이(엑셀)·룩(PDF) — robots.txt 가 허락한 주소만

**표마다 열을 좌표로 맞춘다.** 와코루의 「10月 11月 12月 3Q期間」 처럼 아직 빈 달 뒤에 분기 누계가 바로 오므로, 왼쪽부터 세면 누계가
다음 달 값으로 들어간다. 달 이름표와 겹치지 않는 값은 버린다. 회사별로 정해 두는 것은 '어느 줄이 해외인가' 하나다.

data/monthly_ov_jp.json {"codes": {코드: {"name", "page", "series": [{"id","area","side":"ov|home|all"(all 은 월매출 본 카드를 잇는 데만 쓴다),"base","cur","m": {YYYY-MM: [전년비 지수, 금액|null, 공시일]}, "doc"}]}},
                         "done": [파일 이름], "seen": {IR 주소: 본 날}}
주인은 monthly.yml. 화면은 build.py 의 load_monthly_ov.
"""
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.robotparser
from datetime import date
from pathlib import Path

import pdftext

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "monthly_ov_jp.json"
MIN = "2022-04"
VER = 2                                                   # 읽는 규칙이 바뀌면 올린다 — 본 공시 기록만 비운다(모은 값은 둔다)

# (id, 지역, 구분, 기준, 통화)
CO = {
    "3415": ("TOKYO BASE", "tdnet", [("ov", "해외 합계", "ov", "전점", ""), ("ov2", "해외 합계", "ov", "기존점", ""),
                                     ("home", "일본", "home", "전점", ""), ("home2", "일본", "home", "기존점", ""), ("all", "전사", "all", "전점", "")]),
    "4343": ("イオンファンタジー", "tdnet", [("ov", "해외 합계", "ov", "기존점", ""), ("cn", "중국", "ov", "기존점", ""), ("my", "말레이시아", "ov", "기존점", ""),
                                   ("th", "태국", "ov", "기존점", ""), ("ph", "필리핀", "ov", "기존점", ""), ("id", "인도네시아", "ov", "기존점", ""),
                                   ("vn", "베트남", "ov", "기존점", ""),
                                   ("home", "일본", "home", "전점", ""), ("home2", "일본", "home", "기존점", "")]),
    "7625": ("グローバルダイニング", "tdnet", [("us", "미국", "ov", "전점", "USD")]),
    "7865": ("ピープル", "tdnet", [("ov", "해외 합계", "ov", "매출", "JPY"), ("home", "일본", "home", "매출", "JPY"), ("all", "전사", "all", "매출", "JPY")]),
    "2654": ("アスモ", "tdnet", [("hk", "홍콩", "ov", "매출", "JPY")]),
    "6036": ("KeePer技研", "tdnet", [("ov", "해외 합계", "ov", "매출", "JPY")]),
    "3591": ("ワコールホールディングス", "https://www.wacoalholdings.jp/ir/monthlydata/",
             [("us", "미국", "ov", "납품", "현지통화"), ("eu", "유럽", "ov", "납품", "현지통화"), ("cn", "중국", "ov", "납품", "현지통화"),
              ("home", "일본", "home", "납품", "")]),
    "3382": ("セブン＆アイ・ホールディングス", "https://www.7andi.com/ir/financial/monthly_highlight.html",
             [("us", "미국", "ov", "전점 상품", "현지통화"), ("us2", "미국", "ov", "기존점 상품", "현지통화"),
              ("au", "호주", "ov", "전점 상품", "현지통화"), ("au2", "호주", "ov", "기존점 상품", "현지통화"),
              ("home", "일본", "home", "전점", ""), ("home2", "일본", "home", "기존점", "")]),
    "8029": ("ルックホールディングス", "https://www.look-holdings.jp/irinfo/monthly/",
             [("kr", "한국", "ov", "전점", ""), ("home", "일본", "home", "전점", "")]),
}
MO = re.compile(r"^(\d{1,2})月(?:度)?$")
NUM = re.compile(r"^([+\-−△▲]?)([\d,]+(?:\.\d+)?)(%|千円|百万円)?-*$")
DEAD = re.compile(r"参考情報|昨年の")


def norm(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s)))


def num(t):
    """(값, 부호가 붙었나, 단위) — 숫자 칸이 아니면 None."""
    m = NUM.match(norm(t).lstrip("※"))
    if not m:
        return None
    v = float(m.group(2).replace(",", ""))
    return (-v if m.group(1) in ("-", "−", "△", "▲") else v), bool(m.group(1)), m.group(3) or ""


def label(row):
    """줄 앞쪽의 숫자 아닌 칸을 이은 이름."""
    out = []
    for _a, _b, t in row:
        if num(t) or norm(t) in ("-", "－", "―"):
            break
        out.append(norm(t))
    return "".join(out)


def header(row):
    """달 이름표 줄 → [(가운데, 달|None)]. 분기·누계 칸도 자리를 지킨다(그 칸 값이 옆 달로 새지 않게). 달이 셋 미만이면 None."""
    cols = [((a + b) / 2, int(m.group(1)) if (m := MO.match(norm(t))) and 1 <= int(m.group(1)) <= 12 else None) for a, b, t in row]
    return cols if sum(1 for _x, m in cols if m) >= 3 else None


def by_month(row, cols):
    """줄의 숫자를 가장 가까운 이름표에 붙인다 → {달: (값, 부호, 단위)}. 이름표에서 반 칸 넘게 떨어지면 버린다."""
    xs = sorted(x for x, _m in cols)
    gap = min((b - a for a, b in zip(xs, xs[1:]) if b - a > 4), default=40)
    out = {}
    for a, b, t in row:
        v = num(t)
        if not v:
            continue
        c = (a + b) / 2
        x, m = min(cols, key=lambda p: abs(p[0] - c))
        if m and abs(x - c) <= gap * 0.55:
            if m in out:                                  # 한 달에 값이 둘 — 표를 잘못 짚었다
                return {}
            out[m] = v
    return out


def ym_of(month, start, rep):
    """회계연도 표의 달 → YYYY-MM. start=표의 첫 달, rep=(해, 달) 보고 대상 달이 든 회계연도로 정한다."""
    y0 = rep[0] - (1 if rep[1] < start else 0)
    return f"{y0 + (1 if month < start else 0)}-{month:02d}"


def rep_of(day):
    y, m = int(day[:4]), int(day[5:7])
    return (y - 1, 12) if m == 1 else (y, m - 1)


class Bag:
    """읽은 값 모으기 — 같은 공시 안에서 같은 달이 다른 값으로 두 번 나오면 그 달은 버린다."""

    def __init__(self):
        self.d, self.bad = {}, set()

    def put(self, sid, ym, yoy, amt=None):
        if ym < MIN or (yoy is None and not amt) or (yoy is not None and not 0 < yoy < 10000):
            return
        old = self.d.setdefault(sid, {}).get(ym)
        if old and yoy is not None and old[0] is not None and abs(old[0] - yoy) > 0.6:
            self.bad.add((sid, ym))
            return
        self.d[sid][ym] = [None if yoy is None else round(yoy, 1), amt]

    def out(self, rep=None):
        lim = f"{rep[0]}-{rep[1]:02d}" if rep else "9999"
        return {s: r for s, mm in self.d.items() if (r := {k: v for k, v in mm.items() if (s, k) not in self.bad and k <= lim})}


def rows_of(pages):
    return [r for r in pages if r]


def p3415(pages, day, title):
    bag, rep, cols, n, start = Bag(), rep_of(day), None, {}, 0
    for r in rows_of(pages):
        if h := header(r):
            if cols is None:
                cols, start = h, next(m for _x, m in h if m)
            continue
        if not cols:
            continue
        lab = label(r)
        if "店舗数" in lab:
            break                                         # 뒤는 점포 수 표
        k = "ov" if lab == "海外合計" else "home" if lab in ("日本合計", "国内合計") else "all" if lab == "売上高合計" else ""
        if not k:
            continue
        n[k] = n.get(k, 0) + 1
        if n[k] > (1 if k == "all" else 2):
            continue
        for m, v in by_month(r, cols).items():
            if v[2] == "%":
                bag.put(k + ("" if n[k] == 1 else "2"), ym_of(m, start, rep), v[0])
    return bag.out(rep)


def p4343(pages, day, title):
    who = {"海外計": "ov", "中国": "cn", "マレーシア": "my", "タイ": "th", "フィリピン": "ph", "インドネシア": "id", "ベトナム": "vn"}
    bag, rep, on, cols, home = Bag(), rep_of(day), False, None, single(day, title)
    for r in rows_of(pages):
        t = norm("".join(c[2] for c in r))
        if home and label(r) in ("国内計", "全社計", "売上高合計"):      # 국내는 그달 값만 — 전점·기존점 순서
            v = [x[0] for x in (num(c[2]) for c in r) if x]
            if len(v) >= 6:
                bag.put("home", home, v[0])
                bag.put("home2", home, v[1])
                home = None
        if DEAD.search(t):
            on, cols = False, None
            continue
        if re.search(r"海外子会社.*売上高既存店|^2\)海外", t):
            on, cols = True, None
            continue
        if re.search(r"今月のトピックス|^【", t):
            on = False
        if not on:
            continue
        if h := header(r):
            cols = h
            continue
        sid = who.get(label(r))
        if sid and cols:
            for m, v in by_month(r, cols).items():
                bag.put(sid, ym_of(m, 3, rep), v[0])
    return bag.out(rep)


def p7625(pages, day, title):
    """금액(달러)만 읽는다. 전년비는 줄 이름이 해마다 바뀌어(前年対比 ↔ 既存店前年対比) 두 해 금액으로 셈한다 — from_amounts."""
    bag, rep, cols = Bag(), rep_of(day), None
    for r in rows_of(pages):
        t = norm("".join(c[2] for c in r))
        if "米国連結子会社" in t and (h := header(r)):
            cols = h
        elif cols and re.match(r"売上高\(USD\)", label(r)):
            for m, v in by_month(r, cols).items():
                if v[0] > 10000:
                    bag.put("us", ym_of(m, 1, rep), None, round(v[0]))
            break
    return bag.out(rep)


def from_amounts(s):
    """금액만 있는 줄의 전년비 = 올해 금액 ÷ 전년 같은 달 금액."""
    for ym, v in s["m"].items():
        o = s["m"].get(f"{int(ym[:4]) - 1}{ym[4:]}")
        v[0] = round(v[1] / o[1] * 100, 1) if o and o[1] and v[1] else None


def single(day, title):
    """한 달치 공시 — 제목의 「N月度」 가 발표 전달이나 그 앞달이어야 읽는다(21일~20일로 끊는 회사는 두 달 뒤 1일에 내기도 한다)."""
    y, m = rep_of(day)
    got = re.findall(r"(?<!\d)(\d{1,2})月(?:度|\)|の|$)", norm(title))
    for yy, mm in ((y, m), (y - 1, 12) if m == 1 else (y, m - 1)):
        if got and int(got[-1]) == mm:
            return f"{yy}-{mm:02d}"
    return None


def trio(row):
    v = [x for x in (num(c[2]) for c in row) if x]
    return v if len(v) == 3 and v[2][2] == "%" else None


def p7865(pages, day, title):
    bag, ym, ov = Bag(), single(day, title), None
    if not ym:
        return {}
    for r in rows_of(pages):
        lab = label(r)
        if ov is None and lab.startswith("海外販売"):
            ov = trio(r)
            if ov and abs(ov[1][0] / max(ov[0][0], 1) * 100 - ov[2][0]) > 1:
                return {}                                 # 당기 ÷ 전기 가 적힌 비율과 다르다
            if not ov:
                return {}
        elif ov and lab == "合計":
            tot = trio(r)
            bag.put("ov", ym, ov[2][0], round(ov[1][0] * 1000))
            if tot and tot[0][0] > ov[0][0]:
                bag.put("all", ym, tot[2][0], round(tot[1][0] * 1000))
                h0, h1 = tot[0][0] - ov[0][0], tot[1][0] - ov[1][0]
                bag.put("home", ym, h1 / h0 * 100, round(h1 * 1000))
            break
    return bag.out()


def p2654(pages, day, title):
    bag, rep, mons, sub, prev = Bag(), rep_of(day), None, None, None
    for r in rows_of(pages):
        t = [norm(c[2]) for c in r]
        if len(r) == 6 and all(MO.match(x) for x in t):
            mons, sub = [int(MO.match(x).group(1)) for x in t], None
        elif mons and t == ["前期", "今期", "前期比"] * 6:
            sub = [(c[0] + c[1]) / 2 for c in r]
        elif sub and label(r) == "ケータリング香港" and prev is not None:
            got = {}
            for a, b, x in prev:
                if v := num(x):
                    i = min(range(18), key=lambda i: abs(sub[i] - (a + b) / 2))
                    got[i] = v
            for k, m in enumerate(mons):
                q = [got.get(3 * k + j) for j in range(3)]
                if all(q) and q[1][0] and q[2][2] == "%" and abs(q[1][0] / max(q[0][0], 1) * 100 - q[2][0]) < 1.5:
                    bag.put("hk", ym_of(m, 4, rep), q[2][0], round(q[1][0] * 1e6))
        prev = r
    return bag.out(rep)


def p6036(pages, day, title):
    bag, ym = Bag(), single(day, title)
    for r in rows_of(pages):
        if ym and label(r) == "海外":
            v = [x for x in (num(c[2]) for c in r) if x]
            if len(v) == 2 and v[1][2] == "%" and v[0][0] >= 10000:
                bag.put("ov", ym, v[1][0], round(v[0][0]))
                break
    return bag.out()


def p8029(pages, day, title):
    bag, rep, cols = Bag(), rep_of(day), None
    for r in rows_of(pages):
        t = norm("".join(c[2] for c in r))
        if re.search(r"昨年|前年実績|\d{4}年12月期.*参考", t):
            break
        if h := header(r):
            cols = h
            continue
        lab = label(r)
        sid = "kr" if lab in ("韓国計", "韓国韓国計") else "home" if lab in ("日本計", "日本日本計") else ""
        if sid and cols:
            for m, v in by_month(r, cols).items():
                if v[2] == "%":
                    bag.put(sid, ym_of(m, 1, rep), v[0])
    return bag.out(rep)


def p3591(pages, fy):
    """fy = 회계연도 첫해(2027年3月期 → 2026)."""
    bag, cols = Bag(), None
    for r in rows_of(pages):
        if h := header(r):
            if cols is not None:
                break                                     # 첫 표(주요 자회사 매출)만
            cols = h if next(m for _x, m in h if m) == 4 else None
            continue
        if not cols:
            continue
        lab = label(r)
        sid = ("us" if lab.startswith("ワコールインターナショナル") else "eu" if lab == "ワコールヨーロッパ" else "cn" if lab == "中国ワコール"
               else "home" if lab in ("(株)ワコール", "ワコール(国内)") else "")
        if sid:
            for m, v in by_month(r, cols).items():
                bag.put(sid, f"{fy + (m < 4)}-{m:02d}", v[0])
    return bag.out(rep_of(date.today().isoformat()))


def p3382(sheet, fy):
    """세븐&아이 엑셀. fy = 회계연도 끝 해(2027年2月期 → 2027). 국내는 3월~2월, 해외는 그 전해 1~12월."""
    bag, mode, cols, ent, scope, last = Bag(), "", {}, "", "", 0
    for row in sheet:
        c = {re.sub(r"\d", "", a): norm(v) for a, v in row}
        b = c.get("B", "")
        mon = {k: int(m.group(1)) for k, v in c.items() if (m := re.match(r"^(\d{1,2})月", v))}
        if b.startswith(("国内事業", "海外事業")) and len(mon) >= 3:
            mode = "home" if b.startswith("国内") else "ov"
            if mode == "ov":
                if min(mon.values()) <= last:             # 다음 해 1~3월 표
                    mode = "stop"
                last = max(mon.values())
            cols, ent, scope = mon, "", ""
            continue
        if not cols or mode in ("", "stop"):
            continue
        if b.startswith("7-Eleven,Inc"):
            ent = "us"
        elif b.startswith("7-ElevenAustral"):
            ent = "au"
        elif re.match("セブン.イレブン", b):
            ent = "home"
        elif b and b != "ジャパン" and not b.startswith(("(", "ジャパン")):
            ent = ""                                      # 다른 계열사(이토요카도·요크베니마루)
        if c.get("C"):
            scope = "2" if "既存店" in c["C"] else "" if "全店" in c["C"] else "?"
        what = c.get("D", "") + c.get("E", "")
        if not ent or scope == "?":
            continue
        ok = what.startswith("売上") if ent == "home" else what.startswith("商品売上")
        if not ok:
            continue
        for k, m in cols.items():
            try:
                v = float(c.get(k, ""))
            except ValueError:
                continue
            y = (fy - 1 + (m < 3)) if mode == "home" else fy - 1
            bag.put(ent + scope, f"{y}-{m:02d}", v)
    return bag.out(rep_of(date.today().isoformat()))


READ = {"3415": p3415, "4343": p4343, "7625": p7625, "7865": p7865, "2654": p2654, "6036": p6036, "8029": p8029}


def xlsx(b):
    import io
    import zipfile
    from xml.etree import ElementTree as E
    n = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    z = zipfile.ZipFile(io.BytesIO(b))
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in E.fromstring(z.read("xl/sharedStrings.xml")).findall(n + "si"):
            ss.append("".join(t.text or "" for t in si.iter(n + "t")))
    sheet = sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", x))[0]
    out = []
    for r in E.fromstring(z.read(sheet)).iter(n + "row"):
        row = [[c.get("r"), ss[int(v.text)] if c.get("t") == "s" else v.text]
               for c in r.findall(n + "c") if (v := c.find(n + "v")) is not None and v.text is not None]
        if row:
            out.append(row)
    return out


def merge(rec, got, day, url):
    """새 자료가 헌 값을 이긴다. 달마다 어느 자료의 값인지 날짜로 적는다."""
    n = 0
    for s in rec["series"]:
        for ym, (yoy, amt) in (got.get(s["id"]) or {}).items():
            old = s["m"].get(ym)
            if old and old[2] > day:
                continue
            if not old or old[:2] != [yoy, amt]:
                n += 1
            s["m"][ym] = [yoy, amt, day]
            if ym == max(s["m"]):
                s["doc"] = url
    return n


_RB = {}


def allowed(get, url):
    p = urllib.parse.urlsplit(url)
    if p.netloc not in _RB:
        r = urllib.robotparser.RobotFileParser()
        r.parse((get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=20) or b"").decode("utf-8", "replace").splitlines())
        _RB[p.netloc] = r
    return _RB[p.netloc].can_fetch("Mozilla/5.0", url)


def links(code, page, h):
    """IR 쪽의 월차 파일 [(주소, 구분값)] — 구분값은 회계연도나 발표일."""
    out = []
    for m in re.finditer(r'(?s)<a\b[^>]*href="([^"]+\.(?:pdf|xlsx)(?:\?[^"]*)?)"[^>]*>(.*?)</a>', re.sub(r"(?s)<!--.*?-->", "", h), re.I):
        u, t = urllib.parse.urljoin(page, m.group(1).replace("&amp;", "&")), norm(re.sub(r"<[^>]+>", "", m.group(2)))
        if code == "3591" and (y := re.search(r"月次データ(20\d\d)年3月期", t)):
            out.append((u, int(y.group(1)) - 1))
        elif code == "3382" and "/mh/" in u and (y := re.search(r"(20\d\d)年2月期", t)):
            out.append((u, int(y.group(1))))
        elif code == "8029" and (y := re.search(r"/pdf/(\d\d)(\d\d)(\d\d)[^/]*\.pdf", u)):
            out.append((u, f"20{y.group(1)}-{y.group(2)}-{y.group(3)}"))
    return list(dict.fromkeys(out))


def main():
    import scrape_mon_hist as H
    import scrape_mon_jp as M
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    fresh = old.get("ver") != VER
    codes, seen = old.get("codes") or {}, {} if fresh else old.get("seen") or {}
    done = set() if fresh else set(old.get("done") or [])
    today, log, n_new, n_miss = date.today().isoformat(), [], 0, 0
    try:
        rows = json.loads((HERE / "data" / "monthly_jp.json").read_text(encoding="utf-8"))["rows"]
    except (OSError, ValueError, KeyError):
        rows = []
    until = time.time() + float(os.environ.get("OV_SECS", "500"))
    for code, (name, src, spec) in CO.items():
        rec = codes.setdefault(code, {"name": name, "series": []})
        have = {s["id"]: s for s in rec["series"]}
        rec["series"] = [{**have.get(i, {"m": {}}), "id": i, "area": a, "side": k, "base": b, "cur": c} for i, a, k, b, c in spec]
        if src != "tdnet":
            rec["page"] = src
        jobs = []
        if src == "tdnet":
            items = {r["doc"].rsplit("/", 1)[-1]: (r["date"], r["title"], r["doc"]) for r in rows if r["code"] == code and r.get("doc")}
            if fresh:
                for it in H.listing(code) or []:
                    items.setdefault(it["fn"], (it["date"], it["title"], f"https://www2.jpx.co.jp/disc/{code}0/{it['fn']}"))
                time.sleep(0.4)
            jobs = [(fn, d, t, u) for fn, (d, t, u) in sorted(items.items(), key=lambda x: x[1][0]) if fn not in done]
        elif seen.get(code, "") < today + "T%02d" % (time.gmtime().tm_hour // 6):      # 회사 사이트는 여섯 시간에 한 번
            page = M.get(src, timeout=40) if allowed(M.get, src) else None
            if not page:
                log.append(f"{code} {name}: 쪽을 못 받았다")
                continue
            seen[code] = today + "T%02d" % (time.gmtime().tm_hour // 6)
            ls = links(code, src, page.decode("utf-8", "replace"))
            if not ls:
                log.append(f"{code} {name}: 월차 파일 링크가 없다 — 쪽 모양이 바뀌었나")
            jobs = [(u, k, "", u) for u, k in sorted(ls, key=lambda x: str(x[1])) if u not in done and str(k) >= ("2023" if code == "3382" else "2022")]
        for key, d, t, u in jobs:
            if time.time() > until:
                break
            if src != "tdnet" and not allowed(M.get, u):
                continue
            b = M.get(u, timeout=60)
            if not b and "release.tdnet" in u:
                b = M.get(f"https://www2.jpx.co.jp/disc/{code}0/{key}", timeout=60)
            time.sleep(0.4)
            if not b:
                n_miss += 1
                continue
            try:
                if code == "3382":
                    got, day = p3382(xlsx(b), d), today
                else:
                    pages = pdftext.poppler_cells(b, 12, box=True)
                    if not pages:
                        n_miss += 1
                        continue
                    got, day = (p3591(pages, d), today) if code == "3591" else (READ[code](pages, d, t), d)
            except Exception as e:                        # noqa: BLE001
                log.append(f"{code} {type(e).__name__}: {e} {u}")
                continue
            done.add(key)
            if not got:
                log.append(f"{code} {d} 해외 줄을 못 읽었다: {t or u}")
            n_new += merge(rec, got, day, u)
        for s in rec["series"]:
            if code == "7625":
                from_amounts(s)
    OUT.write_text(json.dumps({"ver": VER, "source": "TDnet 월차 공시·회사 IR — 해외 매출을 따로 내는 회사", "codes": codes, "done": sorted(done), "seen": seen},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"해외 월매출: {len(codes)}곳 · 바뀐 칸 {n_new} · 못 받음 {n_miss}")
    for c, r in codes.items():
        print(" ", c, r["name"], " · ".join(f"{s['area']} {s['base']} {len(s['m'])}달(~{max(s['m'], default='-')})" for s in r["series"]))
    for x in log[:40]:
        print("  !", x)


if __name__ == "__main__":
    main()
