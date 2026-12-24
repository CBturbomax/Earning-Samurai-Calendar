# -*- coding: utf-8 -*-
"""
분기 실적 수집 — 출처: stockanalysis.com

**분기만 모은다.** 연간 막대는 추세를 못 보여준다. 회원님이 보고 싶은 건
"이번 분기가 작년 같은 분기보다 나아졌나"이지 몇 년치 총합이 아니다.

왜 여기인가. 소스 여덟 곳을 같은 잣대로 떠봤다.

  stockanalysis   200  일본·홍콩·미국 모두   <- 이것만 세 시장을 다 준다
  WSJ / 마켓워치   401  막힘
  인베스팅 / IR뱅크 403  막힘
  가부탄           405  막힘
  트레이딩뷰       200  값이 비어서 옴(POST 본문이 따로 필요)
  AA스탁스         200  HTML 표라 부서지기 쉽다

깊이도 확인했다. 야후는 최근 4~5개가 한계였는데 여기는 20개 안팎을 준다.

  도요타   야후 5개  ->  20개 (2021-09 ~ 2026-06)
  텐센트   야후 1개  ->  20개 (2021-06 ~ 2026-03)
  SEA     SEC 연간만 ->  30개 (2018-12 ~ 2026-06)

SEA·알리바바처럼 SEC 에 20-F(연 1회)만 내는 외국 기업도 여기서는 분기가 나온다.
미국 종목은 SEC 가 공식이라 그쪽을 먼저 쓰고(scrape_fin.py), **분기를 못 구한
종목만** 여기서 메운다.

응답은 SvelteKit 의 `__data.json` 이다. 값 대신 배열 색인이 들어 있어 되살려야 한다.
표는 sections[].data 에 세로 배열로 들어 있다:
  datekey / fiscalYear / fiscalQuarter / revenue / gp / opinc / netinccmn / epsdil

**남의 서버다.** 종목이 4천 개라 매시간 전부 두드리면 민폐다. 시총 큰 순으로
조금씩, 한 종목당 요청 한 번, 받아둔 것은 오래 쓴다.

결과: data/financials_intl.json(하루 한 번 합친 것) + data/financials_intl_new.json(그 뒤 바뀐 회사·확인 시각)
**읽는 곳은 파일을 바로 열지 말고 stocks_of() 를 쓴다** — 바로 열면 그날 바뀐 회사가 빠진다.
"""
import json
import os
import re
import sys
import time
import http.client
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "financials_intl.json"
# **큰 파일(21MB)은 하루 한 번만 고쳐 쓴다**(12/24 회원님 "저거 최적화 못해?"). 한 실행에 650곳을 두드려도 새 숫자는
# 한두 곳뿐인데 확인한 시각까지 큰 파일에 적느라 20분마다 통째로 다시 저장됐다. 깃은 이 판을 앞 판이 아니라
# financials.json 과 견줘 담는 일이 잦아 한 판에 4MB 씩, 하루 200MB 가 넘게 저장소가 불었다(그날 쌓인 것의 84%).
# 그래서 큰 파일과 달라진 회사와 모든 회사의 확인 시각(ts)은 작은 파일에 둔다.
NEW = HERE / "data" / "financials_intl_new.json"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

# **손익 표는 /financials/income-statement/ 에 있다**(12/22). 12/9 무렵 소스가 /financials/ 를 요약 페이지로 바꿔서
# 응답은 200 인데 표가 없어 일본·홍콩·유럽이 열흘 넘게 조용히 0건이었다. 또 바뀌면 main() 의 0건 경보가 잡는다.
SA_INTL = "https://stockanalysis.com/quote/{ex}/{code}/financials/income-statement/__data.json?p=quarterly"
SA_US = "https://stockanalysis.com/stocks/{sym}/financials/income-statement/__data.json?p=quarterly"
EXCH = {"jp": "tyo", "hk": "hkg"}

PER_RUN = int(os.environ.get("INTL_PER_RUN", "600"))     # 한 실행에 받을 종목 수
STALE_DAYS = int(os.environ.get("INTL_STALE_DAYS", "10"))
NEAR_DAYS = int(os.environ.get("INTL_NEAR_DAYS", "4"))   # 발표일 언저리는 매일
# 미국 종목 중 SEC 자료의 마지막 분기가 이보다 오래됐으면 여기서 메운다.
# 한 분기(92일)에 발표까지 걸리는 시간을 더해 넉넉히 잡는다.
STALE_QUARTER = int(os.environ.get("INTL_STALE_QUARTER", "150"))
PAUSE = float(os.environ.get("INTL_PAUSE", "0.6"))       # 요청 사이 쉬는 시간
# 600개 × 0.6초 = 6분 남짓. 시간당 600건이면 초당 0.17건이라 남의 서버에 무리는
# 아니다. 옛 자료를 갈아 끼우고 방금 발표한 종목을 따라잡는 동안만 이 속도다.

# 저장 형식 번호. 받는 방식을 고치면 올린다 — 이미 받아둔 기록도 다시 받는다.
#   1 -> 2  야후에서 stockanalysis 로. 분기 4~5개가 20개로 늘고, 연간은 안 담는다.
INTL_VER = 2

BACKOFF = (0, 5, 20, 60)
BLIND_AFTER = 60       # 이만큼 두드려 하나도 못 받으면 소스가 바뀐 것으로 본다
GIVE_UP_AFTER = 6      # 연속 이만큼 막히면 이번 실행은 접는다


class Throttled(Exception):
    """막혔다. '그 회사에 자료가 없다'와 전혀 다른 일이다."""


def get(url, timeout=30, ua=UA):
    """404 는 None(그 종목이 없다), 그 밖의 실패는 Throttled."""
    req = urllib.request.Request(url, headers={
        "User-Agent": ua, "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return None
        raise Throttled(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as e:
        raise Throttled(str(e))


def unflatten(arr):
    """SvelteKit `__data.json` 은 값 자리에 배열 색인을 담는다. 그걸 되살린다.

    같은 값을 여러 군데서 가리키므로 한 번 푼 것은 기억해 두고, 자기 자신을
    가리키는 고리에 빠지지 않게 깊이를 막는다.
    """
    memo = {}

    def walk(i, depth=0):
        if not isinstance(i, int) or i < 0 or i >= len(arr) or depth > 40:
            return i
        if i in memo:
            return memo[i]
        memo[i] = None
        v = arr[i]
        if isinstance(v, dict):
            out = {k: walk(x, depth + 1) for k, x in v.items()}
        elif isinstance(v, list):
            out = [walk(x, depth + 1) for x in v]
        else:
            out = v
        memo[i] = out
        return out

    return walk(0)


def find_tables(o, out=None, depth=0):
    """트리 속에서 재무 표를 찾는다 — datekey 와 revenue 를 함께 가진 dict."""
    if out is None:
        out = []
    if depth > 8:
        return out
    if isinstance(o, dict):
        if isinstance(o.get("datekey"), list) and isinstance(o.get("revenue"), list):
            out.append(o)
        for v in o.values():
            find_tables(v, out, depth + 1)
    elif isinstance(o, list):
        for v in o[:60]:
            find_tables(v, out, depth + 1)
    return out


def find_currency(o, depth=0):
    """통화 표기를 찾는다. 못 찾으면 빈 문자열 — 지어내지 않는다."""
    if depth > 6:
        return ""
    if isinstance(o, dict):
        c = o.get("curr")                     # 손익 페이지는 {"main": 거래 통화, "financial": 재무 통화} 로 준다(12/22)
        if isinstance(c, dict) and re.fullmatch(r"[A-Z]{3}", str(c.get("financial") or "")):
            return c["financial"]
        for k, v in o.items():
            if k.lower() in ("currency", "reportedcurrency", "curr") and isinstance(v, str):
                s = v.strip().upper()
                if re.fullmatch(r"[A-Z]{3}", s):
                    return s
        for v in o.values():
            got = find_currency(v, depth + 1)
            if got:
                return got
    elif isinstance(o, list):
        for v in o[:40]:
            got = find_currency(v, depth + 1)
            if got:
                return got
    return ""


def num(v):
    """'1,234' 이나 '-' 같은 것들이 섞여 온다. 숫자만 받는다."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        s = v.replace(",", "").strip()
        if re.fullmatch(r"-?\d+(\.\d+)?([eE][-+]?\d+)?", s):
            return float(s)
    return None


def label_of(end):
    """분기말 날짜 -> '2Q26'. **끝난 날이 아니라 기간의 한가운데**로 가른다.

    회계 분기는 달력에 딱 맞지 않는다. 끝난 날로 가르면 이렇게 어긋난다.

      코카콜라  1~3월 분기가 4월 3일에 끝난다  -> 2Q26 (틀림, 1Q26 이 맞다)
      모토로라  4~6월 분기가 7월 4일에 끝난다  -> 3Q26 (틀림, 2Q26 이 맞다)

    끝나기 45일 전, 즉 기간 한가운데를 보면 제대로 갈린다.
    """
    d = date.fromisoformat(end) - timedelta(days=45)
    return f"{(d.month - 1) // 3 + 1}Q{d.year % 100:02d}"


DATE_RE = re.compile(r"^20\d\d-\d\d-\d\d$")


def parse(txt):
    """응답 -> {종료일: (매출, 영업이익, 순이익)} 과 통화."""
    body = json.loads(txt)
    best, cur = {}, ""
    for node in body.get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "data":
            continue
        arr = node.get("data")
        if not isinstance(arr, list):
            continue
        tree = unflatten(arr)
        cur = cur or find_currency(tree)
        for t in find_tables(tree):
            dates = t.get("datekey") or []
            rev = t.get("revenue") or []
            opi = t.get("opinc") or []
            ni = t.get("netinccmn") or []
            gp = t.get("gp") or []
            got = {}
            for i, dk in enumerate(dates):
                if not isinstance(dk, str) or not DATE_RE.match(dk):
                    continue
                r = num(rev[i]) if i < len(rev) else None
                if r is None:
                    continue
                got[dk] = (r,
                           num(opi[i]) if i < len(opi) else None,
                           num(ni[i]) if i < len(ni) else None,
                           num(gp[i]) if i < len(gp) else None)
            if len(got) > len(best):
                best = got
    return best, cur


def series(url):
    """한 종목의 분기 시계열. 없으면 None."""
    for wait in BACKOFF:
        if wait:
            print(f"      막혔다. {wait}초 쉬고 다시", file=sys.stderr, flush=True)
            time.sleep(wait)
        try:
            txt = get(url)
        except Throttled:
            continue
        if txt is None:
            return None                       # 그 종목이 없다. 재시도해도 없다.
        try:
            rows, cur = parse(txt)
        except (ValueError, TypeError) as e:
            raise Throttled(f"응답을 못 읽었다: {e}")
        if not rows:
            return None
        ends = sorted(rows)
        return {
            "v": INTL_VER,
            "freq": "Q",
            "cur": cur,
            "src": "sa",
            "points": [{
                "label": label_of(e),
                "end": e,
                "rev": rows[e][0],
                "opi": rows[e][1],
                "ni": rows[e][2],
                "gp": rows[e][3],               # 매출총이익 — 「실적 비교」의 GPM(12/8). 페이지에는 안 싣고 gp_q.json 으로 따로 낸다
            } for e in ends],
            "gpv": 1,
        }
    raise Throttled("네 번 다 실패")


GP_OUT = HERE / "data" / "gp_q.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write(path, obj):
    """옆에 쓰고 이름을 바꾼다 — 시간이 차서 끊겨도 반쯤 쓴 파일이 남지 않는다."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def merged(big, new):
    """큰 파일 위에 그 뒤 바뀐 회사를 얹는다. 큰 파일의 날짜가 더 새것이면 이미 합친 뒤라 얹지 않는다."""
    out = dict(big.get("stocks") or {})
    if (new.get("day") or "") >= (big.get("day") or ""):
        out.update(new.get("stocks") or {})
    return out


def read_new(path):
    """작은 파일. 깨졌으면 비운 것으로 친다 — 하루 늦은 숫자가 통째로 없는 것보다 낫다."""
    try:
        return read(path)
    except (ValueError, OSError) as e:
        print(f"  ! {path.name} 읽기 실패: {e}", file=sys.stderr)
        return {}


def stocks_of(path):
    """data/ 의 실적 파일 하나 -> {열쇠: 기록}. 해외 실적이면 그날 바뀐 회사까지 얹는다."""
    path = Path(path)
    big = read(path)
    return merged(big, read_new(path.with_name(NEW.name))) if path.name == OUT.name else big.get("stocks", {})


def keep_old(prev, rec):
    """소스는 **최근 20분기만** 준다. 새 분기가 들어올 때마다 맨 앞 분기가 밀려나 우리 기록에서도 한 칸씩 사라지고 있었다
    (넉 달에 6,902종목 8,075분기, 12/24) — 앞서 받아 둔 옛 분기를 남긴다.
    통화가 같고 겹치는 분기 넷 이상의 매출이 대체로(70%) 같을 때만: 결산 기준이나 물가 조정(아르헨티나)이 통째로 바뀐 회사는 옛 값을 잇지 않는다."""
    old, new = (prev or {}).get("points") or [], rec.get("points") or []
    if not old or not new or (prev.get("cur") or "") != (rec.get("cur") or "") or (prev.get("freq") or "Q") != rec.get("freq"):
        return rec
    now, first = {p["end"]: p.get("rev") for p in new}, min(p["end"] for p in new)
    same = [abs(p["rev"] / now[p["end"]] - 1) <= 0.02 for p in old if p.get("rev") and now.get(p["end"])]
    if len(same) < 4 or sum(same) < 0.7 * len(same):
        return rec
    gone = [p for p in old if "2017" <= p["end"] < first]
    return dict(rec, points=gone + new) if gone else rec


def bare(rec):
    """확인 시각을 뗀 기록."""
    return {k: v for k, v in rec.items() if k != "ts"}


def fold(stocks, big):
    """그동안 바뀐 회사를 큰 파일에 합친다 — 하루(UTC) 한 번, 실행 첫머리에. 바뀐 것이 없으면 그대로 둔다."""
    day, st = date.today().isoformat(), {k: bare(r) for k, r in stocks.items()}
    if big.get("day") == day or st == big.get("stocks"):
        return big
    big = {
        "source": "stockanalysis.com (분기 실적)",
        "note": ("분기만 담는다. 연간 막대는 추세를 못 보여준다. "
                 "미국은 SEC 가 먼저이고, 분기를 못 구한 종목만 여기서 메운다. "
                 "day 뒤로 바뀐 회사는 financials_intl_new.json 에 있다."),
        "day": day,
        "count": sum(1 for r in st.values() if r.get("points")),
        "stocks": st,
    }
    write(OUT, big)
    return big


def save(stocks, big):
    """큰 파일과 달라진 회사와 모든 회사의 확인 시각 — 작은 파일에."""
    st = big.get("stocks") or {}
    diff = {k: r for k, r in ((k, bare(r)) for k, r in stocks.items()) if r != st.get(k)}
    write(NEW, {"day": big.get("day", ""), "stocks": diff,
                "ts": {k: r["ts"] for k, r in stocks.items() if r.get("ts")}})
    return len(diff)


def write_gp(have):
    """「실적 비교」 탭이 GP·GPM 을 그릴 때 따로 받아 가는 작은 파일(12/8).
    페이지(index.html)에 넣으면 33MB 가 더 커지므로 탭에서 필요할 때만 받는다.
    {"q": {열쇠: [통화, 첫 분기 번호, [GP…], [매출…]]}} — 분기 번호 = 연도×4 + (분기−1)(달력 분기, label_of 와 같은 45일 규칙),
    값은 백만 단위(그 회사 통화). GP 와 매출을 같은 소스에서 함께 실어야 GPM 이 맞는다."""
    def mil(v):
        if v is None:
            return None
        x = v / 1e6
        return round(x) if abs(x) >= 100 else round(x, 2)
    def rd(f):
        try:
            return json.loads((HERE / "data" / f).read_text(encoding="utf-8"))["stocks"]
        except (OSError, ValueError, KeyError):
            return {}
    jp, gf, em = rd("gp_jp.json"), rd("gp_fill.json"), rd("financials_hk_em.json")   # 상세창과 같은 채우기(12/22, build.load_fin)
    gn = rd("gp_notes_us.json")                # 미국 빈 GPM — SEC 공시 원자료·보도자료에서 찾은 것(12/24) — 빈 분기만

    def filled(k, points):
        """빈 GPM 을 채우고 틀린 칸을 비운 점들 — build.load_fin 과 같은 순서."""
        import gp_clean
        import gp_hk
        import scrape_gp_jp
        from scrape_gp_us import fill, fill_notes
        pts = [dict(p) for p in points or []]
        gp_clean.clean(pts, k[:2] != "us")
        c = k[3:]
        if k[:2] == "jp" and (c in jp or c in scrape_gp_jp.NONE):
            scrape_gp_jp.put(pts, c, (jp.get(c) or {}).get("q") or {}, (jp.get(c) or {}).get("v"))
        if k in gf:
            fill(pts, gf[k])
        if k[:3] == "us:" and k[3:] in gn:
            fill_notes(pts, gn[k[3:]])
        if k[:2] == "hk" and (em.get(k) or {}).get("cum"):
            gp_hk.fill(pts, em[k]["cum"])
            gp_clean.mixed(pts, em[k]["cum"])
        gp_clean.clean(pts, k[:2] != "us")
        for p in pts:
            if p.get("gpr") is not None and p.get("rev"):
                p["gp"] = p["gpr"] * p["rev"]
        return pts
    out = {}
    for k, rec in have.items():
        cells = {}
        for p in filled(k, rec.get("points")):
            if p.get("gp") is None or not p.get("rev") or not p.get("end"):
                continue
            lab = label_of(p["end"])
            i = (2000 + int(lab[2:])) * 4 + int(lab[0]) - 1
            cells[i] = (mil(p["gp"]), mil(p["rev"]))
        if not cells:
            continue
        a, b = min(cells), max(cells)
        out[k] = [rec.get("cur") or "", a,
                  [cells.get(i, (None, None))[0] for i in range(a, b + 1)],
                  [cells.get(i, (None, None))[1] for i in range(a, b + 1)]]
    # 미국 SEC 종목(financials.json — scrape_fin.py)의 GP 도 싣는다(회원님 12/21 실적 차트 GPM 선).
    # SEC 는 1Q18 부터라 깊다 — 겹치는 분기는 SEC 를 남기고, SEC 에 없는 최근 분기만 stockanalysis 로 메운다.
    # 분기 이름은 SEC 기록의 이름(label)을 쓰되 뒤로 갈수록 커야 한다(코스트코처럼 두 분기가 한 이름이면 다음으로 민다).
    try:
        sec = json.loads((HERE / "data" / "financials.json").read_text(encoding="utf-8")).get("stocks") or {}
    except (OSError, ValueError):
        sec = {}
    try:                                       # 원가를 회사 고유 항목으로 내는 곳(12/22, scrape_gp_us.py)
        own = json.loads((HERE / "data" / "gp_us.json").read_text(encoding="utf-8"))["stocks"]
    except (OSError, ValueError, KeyError):
        own = {}
    n_sec = 0
    for t, rec in sec.items():
        if rec.get("freq") != "Q" or (rec.get("cur") or "USD") != "USD":
            continue
        cells, prev = {}, None
        pts = [dict(p) for p in rec.get("points") or []]
        if t in own:
            from scrape_gp_us import fill
            fill(pts, own[t]["q"], own[t].get("over"))
        if "us:" + t in gf:
            from scrape_gp_us import fill
            fill(pts, gf["us:" + t])
        if t in gn:
            from scrape_gp_us import fill_notes
            fill_notes(pts, gn[t])
        for p in pts:
            if p.get("gpr") is not None and p.get("rev"):
                p["gp"] = p["gpr"] * p["rev"]
            lab = p.get("label") or ""
            if not re.fullmatch(r"[1-4]Q\d\d", lab):
                continue
            i = (2000 + int(lab[2:])) * 4 + int(lab[0]) - 1
            if prev is not None and i <= prev:
                i = prev + 1
            prev = i
            if p.get("gp") is not None and p.get("rev"):
                cells[i] = (mil(p["gp"]), mil(p["rev"]))
        if not cells:
            continue
        k = "us:" + t
        old = out.get(k)
        if old and (old[0] or "USD") == "USD":
            for n, (g, r) in enumerate(zip(old[2], old[3])):
                if g is not None and r and (old[1] + n) not in cells and (old[1] + n) > max(cells):
                    cells[old[1] + n] = (g, r)
        a, b = min(cells), max(cells)
        out[k] = ["USD", a, [cells.get(i, (None, None))[0] for i in range(a, b + 1)],
                  [cells.get(i, (None, None))[1] for i in range(a, b + 1)]]
        n_sec += 1
    if n_sec:
        print(f"  매출총이익(SEC) {n_sec:,}종목 합침")
    tmp = GP_OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source": "stockanalysis.com 분기 매출총이익(gp)·매출", "q": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(GP_OUT)
    print(f"  매출총이익 {len(out):,}종목 -> {GP_OUT.name}")


def url_for(market, code):
    """stockanalysis 주소. 일본은 tyo/7203, 홍콩은 hkg/0700, 미국은 stocks/SE."""
    if market == "us":
        return SA_US.format(sym=code.lower().replace(".", "-"))
    if market == "hk":
        digits = re.sub(r"\D", "", code)
        if not digits:
            return ""
        return SA_INTL.format(ex="hkg", code=f"{int(digits):04d}")
    if market == "eu":                    # 유럽은 거래소가 회사마다 다르다 — companies_eu 의 sa(거래소/코드)
        from companies_eu import COMPANIES as _EU
        sa = (_EU.get(code) or {}).get("sa") or ""
        if "/" not in sa:
            return ""
        ex, c = sa.split("/", 1)
        return SA_INTL.format(ex=ex, code=c)
    return SA_INTL.format(ex=EXCH.get(market, ""), code=code)


def us_needs_quarters():
    """미국 중 SEC 로 분기를 못 구한 종목. SEA·알리바바 같은 외국 기업들이다.

    미국은 SEC 가 공식이라 그쪽이 먼저다. 다만 20-F(연 1회)만 내는 회사는 SEC 에
    분기가 아예 없어서 연간 막대밖에 안 나온다 — 그건 회원님이 원하는 그림이 아니다.
    """
    p = HERE / "data" / "financials.json"
    if not p.exists():
        return set()
    try:
        got = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
    except (ValueError, OSError):
        return set()
    stale = (date.today() - timedelta(days=STALE_QUARTER)).isoformat()
    reported = reported_quarters()
    out = set()
    for sym, rec in got.items():
        code = sym.split(":")[-1]
        pts = rec.get("points") or []
        last = pts[-1].get("end", "") if pts else ""
        # 분기가 아니거나, 너무 짧거나, 최근 분기가 오래됐으면 메운다.
        if rec.get("freq") != "Q" or len(pts) < 8 or last < stale:
            out.add(code)
            continue
        # **이미 발표한 분기가 차트에 없으면** 메운다. 이게 없으면 방금 발표한
        # 회사가 며칠씩 옛 분기에 머문다 — SEC 는 실적 발표가 아니라 10-Q 가
        # 올라와야 값이 생기는데 그 사이가 며칠에서 몇 주다. 루멘텀이 그랬다:
        # 8/11 에 6월 분기를 발표했는데 차트는 3월 분기에서 멈춰 있었다.
        done = reported.get(code)
        if done and done > last:
            out.add(code)
            continue
        # 최근 네 분기 중 둘 이상 영업이익이 비면 메운다 — SEC 에 영업이익 태그를
        # 안 다는 회사(제약·정유·주택…)는 영업이익률 선이 통째로 빠진다(10/30).
        if sum(1 for p in pts[-4:] if p.get("opi") is None) >= 2:
            out.add(code)
    return out


FY_RE = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월")


def reported_quarters():
    """{미국 코드: 이미 발표한 가장 최근 분기의 종료일}.

    캘린더에 '지난 날짜 + 결산기'가 들어 있으므로, 회사가 무슨 분기를 발표했는지
    알 수 있다. 발표일이 지났으면 그 분기는 세상에 나온 것이다.
    """
    p = HERE / "data" / "earnings_us.json"
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    today = date.today().isoformat()
    out = {}
    for r in d.get("rows", []):
        code, day = r.get("code"), r.get("date") or ""
        if not code or not day or day > today:
            continue
        m = FY_RE.search(r.get("fy") or "")
        if not m:
            continue
        y, mo = int(m.group(1)), int(m.group(2))
        # 그 달의 끝 언저리. 회사마다 며칠씩 다르니 넉넉히 앞으로 잡는다.
        end = date(y, mo, 20).isoformat()
        if end > out.get(code, ""):
            out[code] = end
    return out


def targets():
    """{시장:코드: 시총} — 시총 큰 순으로 채우려고 같이 본다."""
    caps = {}
    p = HERE / "data" / "caps.json"
    if p.exists():
        try:
            caps = json.loads(p.read_text(encoding="utf-8")).get("caps", {})
        except (ValueError, OSError):
            pass
    out = {}
    # 일본은 소스가 둘이다. 닛케이(earnings.json)는 앞으로의 예정만 주고, 발표를
    # 마친 회사는 TDnet 쪽(earnings_jp_past.json)에만 있다 — 3093 트레저팩토리가
    # 여기 빠져서 캘린더에는 뜨는데 실적 차트가 없었다. **캘린더에 뜨는 종목은
    # 전부 우주에 넣는다.**
    for market, fn in (("jp", "earnings.json"), ("jp", "earnings_jp_past.json"),
                       ("jp", "earnings_jp_sched.json"), ("hk", "earnings_hk.json")):
        f = HERE / "data" / fn
        if not f.exists():
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in d.get("rows", []):
            c = r.get("code")
            if c:
                k = f"{market}:{c}"
                out[k] = caps.get(k) or 0

    # 미국은 SEC 로 분기를 못 구한 종목만.
    need = us_needs_quarters()
    f = HERE / "data" / "earnings_us.json"
    if need and f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            d = {}
        for r in d.get("rows", []):
            c = r.get("code")
            if c and c in need:
                k = "us:" + c
                out[k] = max(out.get(k, 0), r.get("cap") or 0)
    # 나스닥 캘린더에 없는 미국 상장 외국 회사(scrape_us_fpi.py) — SEC 분기가 없으니 전부.
    try:
        for r in json.loads((HERE / "data" / "earnings_us_fpi.json").read_text(encoding="utf-8")).get("rows", []):
            k = "us:" + r["code"]
            out[k] = max(out.get(k, 0), r.get("cap") or 0)
    except (ValueError, OSError):
        pass
    return out


def announcements():
    """{시장:코드: (가장 가까운 발표일까지 며칠, 이미 지난 마지막 발표일)}.

    뒤엣값이 중요하다. **우리가 받아둔 시점이 그 발표보다 앞서면** 우리 기록은
    그 발표를 못 담은 것이다 — 지금 당장 다시 받아야 한다.
    """
    today = date.today()
    tstr = today.isoformat()
    out = {}
    for market, fn in (("jp", "earnings.json"), ("jp", "earnings_jp_past.json"),
                       ("jp", "earnings_jp_sched.json"),
                       ("hk", "earnings_hk.json"), ("us", "earnings_us.json"),
                       ("us", "earnings_us_fpi.json")):
        f = HERE / "data" / fn
        if not f.exists():
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in d.get("rows", []):
            c = r.get("code")
            if not c:
                continue
            try:
                gap = abs((date.fromisoformat(r.get("date") or "") - today).days)
            except ValueError:
                continue
            k = f"{market}:{c}"
            cur = out.get(k, (9999, ""))
            day = r.get("date") or ""
            out[k] = (min(cur[0], gap),
                      max(cur[1], day) if day <= tstr else cur[1])
    return out


def now_stamp():
    """UTC 로 분까지. 날짜 문자열과 견줘도 앞뒤가 맞다(ISO 라 사전순 = 시간순)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")


def missing_announced(rec, last_ann):
    """발표는 났는데 그 분기가 우리 기록에 없나.

    **'언제 받았나'로 따지면 안 된다.** 예전에는 받아둔 날짜가 발표일보다
    앞서는지만 봤는데, 날짜끼리 견주니 **같은 날이면 앞뒤를 가릴 수가 없다.**
    일본 회사는 오후 3시(한국 시각)에 발표하는데 우리는 그날 아침에 이미 받아
    뒀으므로 '오늘 받았다'가 되어 열흘 동안 다시 안 받았다. 회원님이 오후에
    보면 3월 분기에 멈춰 있었다.

    그래서 **'무엇을 가졌나'로 따진다.** 발표일 두어 달 앞에서 끝난 분기가
    우리에게 없으면 그 발표는 안 담긴 것이다. 시장마다 결산기 표기가 제각각인데
    (일본 '3月期 第１', 홍콩 영어 한 문장) 이 방법은 그걸 안 읽어도 된다.
    """
    pts = (rec or {}).get("points") or []
    if not pts:
        return True
    last = pts[-1].get("end") or ""
    try:
        want = (date.fromisoformat(last_ann) - timedelta(days=100)).isoformat()
    except ValueError:
        return False
    return last < want


# 소스 주소가 바뀌어 헛걸음한 기간 — 이때 찍힌 '자료 없음' 표시는 믿지 않는다. 표시를 그대로 두면 새로 상장한 회사는
# 60일 동안 다시 두드리지 않고, 방금 발표한 회사는 옛 분기에 멈춘다.
BLIND = ("2026-12-09", "2026-12-22T00:22")     # 끝 = 고친 코드로 처음 돈 시각. 더 늦게 잡으면 새로 확인한 '없음'까지 지워 되풀이한다


def forget_blind(old):
    """헛걸음 기간에 '없음'으로 찍힌 기록의 시각을 지워 다시 받게 한다. 값(points)은 건드리지 않는다."""
    n = 0
    for rec in old.values():
        if rec.get("none") and BLIND[0] <= (rec.get("ts") or "") < BLIND[1]:
            rec["ts"] = ""
            n += 1
    return n


def source_alive():
    """자료가 늘 있는 회사(애플·마이크로소프트)로 소스가 살아 있는지 본다. 대기줄 앞에 원래 자료 없는 회사만 몰리면
    60곳이 다 0건이라 눈이 먼 것으로 잘못 보고, '없음'도 안 남겨 다음 실행이 같은 60곳에서 또 멈췄다(12/22)."""
    for code in ("AAPL", "MSFT"):
        try:
            if series(url_for("us", code)):
                return True
        except Throttled:
            pass
    return False


def queue(old, cand, ann):
    """받을 순서.

    -1순위 **발표는 났는데 그 분기가 우리 기록에 없는 것** — 새치기시킨다.
           이게 없으면 어제 발표한 회사가 삼천 개 대기줄 뒤에 서서 몇 시간을
           기다린다(루멘텀이 그랬다).
     0순위 아직 못 받았거나 저장 형식이 헌 것
     1순위 발표일 언저리인데 오늘 아직 안 받은 것
     2순위 받은 지 오래된 것
     3순위 여기에도 자료가 없던 것 — 아주 가끔만
    같은 순위 안에서는 시가총액이 큰 쪽부터.
    """
    today = date.today().isoformat()
    stale = (date.today() - timedelta(days=STALE_DAYS)).isoformat()
    cold = (date.today() - timedelta(days=STALE_DAYS * 6)).isoformat()
    recent = (date.today() - timedelta(days=45)).isoformat()
    # 소스가 발표 당일 바로 싣지 않을 때가 있다. 그렇다고 매 실행마다 다시
    # 두드리면 그 몇백 종목이 대기줄을 통째로 차지한다 — 다만 이 종목들은
    # -1순위라 어차피 새치기 셋에 하나만 끼워 넣으므로(아래) 대기줄을 통째로
    # 차지하지는 못한다. 실행 주기가 5분으로 당겨졌으니 재시도 간격도 맞춰
    # 당긴다 — 세 시간이면 크론을 아무리 당겨도 소용이 없다.
    retry = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M")
    picks = []
    try:                                       # 빌드가 적은 빈칸 점검 — 발표했는데 그 분기가 없는·가운데가 빈·영업이익 빈 회사
        aj = json.loads((Path(__file__).parent / "data" / "audit_gaps.json").read_text(encoding="utf-8"))
        hot = {r[0] for c in ("stale", "gap", "opi") for r in (aj.get("items") or {}).get(c, []) if r[1] >= 0.1}
    except (OSError, ValueError):
        hot = set()
    for k, cap in cand.items():
        rec = old.get(k)
        gap, last_ann = ann.get(k, (9999, ""))
        if k in hot and rec and (rec.get("ts") or "") < retry:
            picks.append((-0.5, -cap, k))
            continue
        if (last_ann >= recent and missing_announced(rec, last_ann)
                and (rec.get("ts") if rec else "") < retry):
            picks.append((-1, -cap, k))
            continue
        if not rec or rec.get("v") != INTL_VER:
            pri = 0
        else:
            ts = rec.get("ts") or ""
            if not rec.get("points"):
                if ts >= cold:
                    continue          # 여기에도 없는 종목. 자주 두드리지 않는다.
                pri = 3
            elif gap <= NEAR_DAYS and ts < today:
                pri = 1
            elif ts < stale or not rec.get("gpv"):
                pri = 2               # gpv 없음 = 매출총이익을 담기 전(12/8)에 받은 것 — 한 바퀴 다시 받는다
            else:
                continue              # 아직 싱싱하다.
        picks.append((pri, -cap, k))
    picks.sort()
    # **발표 직후 그룹이 대기줄을 독식하지 못하게 섞는다.** 실적 시즌 절정에는
    # '방금 발표해서 다시 받아야 할' 종목만 700을 넘는다 — 그러면 아직 한 번도
    # 못 받은 종목(팝마트가 그랬다)이 매 실행 뒤로 밀려 영영 차례가 안 온다.
    # 새치기 셋에 밀린 것 하나 꼴로 끼워 넣으면 새 발표도 빠르게 담으면서
    # 못 받은 종목도 반드시 줄어든다.
    neg = [k for p, _c, k in picks if p < 0]
    rest = [k for p, _c, k in picks if p >= 0]
    out, i, j = [], 0, 0
    while i < len(neg) or j < len(rest):
        for _ in range(3):
            if i < len(neg):
                out.append(neg[i]); i += 1
        if j < len(rest):
            out.append(rest[j]); j += 1
    return out


def main():
    probe = "--probe" in sys.argv
    OUT.parent.mkdir(parents=True, exist_ok=True)

    if probe:
        # 인자로 '시장:코드' 를 주면 그것만 본다. 오늘 발표한 회사가 소스에
        # 실렸는지 확인할 때 쓴다.
        want = [a for a in sys.argv[1:] if ":" in a and not a.startswith("-")]
        picks = ([(c, *c.split(":", 1)) for c in want] or
                 [("도요타", "jp", "7203"), ("소니", "jp", "6758"),
                  ("텐센트", "hk", "00700"), ("알리바바", "hk", "09988"),
                  ("SEA", "us", "SE"), ("알리바바 ADR", "us", "BABA")])
        for label, market, code in picks:
            u = url_for(market, code)
            print(f"\n===== {label} {market}:{code}\n  {u}")
            try:
                s = series(u)
            except Throttled as e:
                print("  실패:", e)
                continue
            if not s:
                print("  자료 없음")
                continue
            p = s["points"]
            print(f"  분기 {len(p)}개 · 통화 {s['cur'] or '(모름)'} · "
                  f"{p[0]['label']} ~ {p[-1]['label']}")
            for x in p[-3:]:
                print(f"    {x['label']} 매출 {x['rev']:>16,.0f} "
                      f"영업이익 {x['opi'] if x['opi'] is None else format(x['opi'], ',.0f'):>14}")
        return

    big = {}
    try:
        big = read(OUT)
    except (ValueError, OSError):
        pass
    new = read_new(NEW)
    ts = new.get("ts") or {}
    old = {k: dict(r, ts=max(ts.get(k) or "", r.get("ts") or "")) for k, r in merged(big, new).items()}
    big = fold(old, big)

    n_blind = forget_blind(old)
    if n_blind:
        print(f"  소스 주소가 바뀐 동안 '없음'으로 찍힌 {n_blind:,}종목을 다시 받는다")
    cand = targets()
    ann = announcements()
    pending = queue(old, cand, ann)
    todo = pending[:PER_RUN]
    print(f"  받아야 할 종목 {len(pending):,}개 중 이번에 {len(todo)}개 "
          f"(가진 것 {len(old):,}개 / 후보 {len(cand):,}개)")

    today = date.today().isoformat()
    stocks = dict(old)
    got, streak, tried, blind = 0, 0, 0, False
    for i, k in enumerate(todo):
        market, code = k.split(":", 1)
        u = url_for(market, code)
        rec = None
        if u:
            try:
                rec = series(u)
                streak = 0
            except Throttled as e:
                streak += 1
                print(f"    {k} 막힘: {e}", file=sys.stderr, flush=True)
                if streak >= GIVE_UP_AFTER:
                    print(f"  연속 {streak}종목이 막혔다. 이번 실행은 여기서 접는다.",
                          file=sys.stderr, flush=True)
                    break
                continue              # 막힌 종목은 기록을 건드리지 않는다
        tried += 1
        if rec:
            got += 1
            rec = keep_old(stocks.get(k), rec)
        else:
            rec = dict(stocks.get(k) or {})
            rec["none"] = 1           # 두드려 봤지만 없더라는 표시
        rec["v"] = INTL_VER
        # 날짜만 남기면 '발표 직전에 받은 것'과 '발표 뒤에 받은 것'을 못 가른다.
        rec["ts"] = now_stamp()
        stocks[k] = rec
        if i % 25 == 24:
            print(f"    {i+1}/{len(todo)} (확보 {got})", flush=True)
            save(stocks, big)
        time.sleep(PAUSE)
        if tried == BLIND_AFTER and got == 0:
            blind = not source_alive()
            if blind:
                break

    # **두드린 종목이 전부 '없음'이면 회사가 아니라 우리 눈이 먼 것이다**(12/22 — 주소가 바뀌어 열흘 넘게 0건인데
    # 아무도 몰랐다). '없음' 표시를 남기지 않고 지난 기록 그대로 두고, 단계를 빨갛게 끝낸다.
    if blind:
        stocks = dict(old)
    have = {k: v for k, v in stocks.items() if v.get("points")}
    n_diff = save(stocks, big)

    write_gp(have)
    if blind:
        print(f"::error::stockanalysis — {tried}종목을 두드려 하나도 못 받았다. 페이지 주소나 모양이 바뀐 것 같다(SA_INTL·find_tables).")

    def cnt(m):
        return sum(1 for k in have if k.startswith(m))
    deep = [len(v["points"]) for v in have.values()]
    print(f"\n{len(have):,}종목 (자료 없는 종목 {len(stocks)-len(have):,} 표시만) · "
          f"{big.get('day', '')} 뒤로 바뀐 {n_diff:,}곳 -> {NEW.name}")
    print(f"  일본 {cnt('jp:'):,} · 홍콩 {cnt('hk:'):,} · 미국 보충 {cnt('us:'):,}")
    if deep:
        deep.sort()
        print(f"  분기 개수 중앙값 {deep[len(deep)//2]}개 "
              f"(가장 짧은 것 {deep[0]}개 · 가장 긴 것 {deep[-1]}개)")
    if blind:
        sys.exit(1)


if __name__ == "__main__":
    main()
