# -*- coding: utf-8 -*-
"""일본 월매출(月次)의 **숫자**를 첨부 PDF 에서 뽑는다.

`scrape_jp_tdnet.py` 가 '언제 무엇을 냈나'와 첨부 주소까지 담아 둔다. 여기서는
그 첨부를 받아 `montable.py` 로 **달별 매출·전년동월비**를 읽는다.

  data/monthly_jp.json   (누가 언제 냈나)  ->  여기  ->  data/monthly_nums_jp.json

**왜 따로 두나.** 목록 훑기는 HTML 한 장이라 3분마다 돌려도 싸지만, 첨부는
종목마다 200KB 쯤이다. 파일 주인을 갈라 두는 이 저장소의 규칙대로 새 파일을
쓰고, 한 번 뜯어 본 공시는 주소로 건너뛴다.

**쌓아 두고 지우지 않는다.** TDnet 은 첨부를 한 달쯤만 두므로 창 밖으로 밀려난
달은 어느 길로도 다시 못 받는다. 여기 쌓인 만큼이 이력의 전부고, 돌수록 길어진다.

**못 읽으면 안 담는다.** 암호가 걸렸거나(실측 70건 중 4건) 표가 그림이거나
달 이름표를 못 찾으면 그 공시는 숫자 없이 지나간다 — 화면에는 지금처럼 원문
링크만 남는다. 없는 값을 지어 넣지 않는다.

  python scrape_mon_jp.py            # 새로 나온 공시만
  python scrape_mon_jp.py --probe 7685   # 한 종목만 뜯어 본다
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import montable
import pdftext

HERE = Path(__file__).resolve().parent
SRC = HERE / "data" / "monthly_jp.json"
MAIN_OUT = HERE / "data" / "monthly_nums_jp.json"
# 3분 루프(fresh.yml)는 **오늘 막 나온 공시만** 따로 파일에 읽는다(11/04 회원님: "알람만 뜨고 숫자가 안 채워진다"). 파일 주인을
# 가르려고 경로를 나눈다 — 본 파일은 monthly.yml, 이 파일은 fresh.yml. 빌드가 둘을 합친다.
OUT = Path(os.environ["MON_OUT"]) if os.environ.get("MON_OUT") else MAIN_OUT
RECENT_DAYS = int(os.environ.get("MON_RECENT_DAYS", "0"))

# 뜯는 규칙이 바뀌면 올린다. **본 공시 기록만** 비우고 모아둔 값은 남긴다 —
# 창 밖으로 밀려난 공시는 다시 못 받으므로 값을 버리면 영영 잃는다.
PARSE_VER = 10

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
PER_RUN = int(os.environ.get("MON_PDF_PER_RUN", "80"))
# **스스로 시간을 잰다.** 워크플로의 `timeout` 이 먼저 닿으면 프로세스가 통째로
# 죽어 그 바퀴에 받은 것을 저장도 못 한다 — 그러면 다음 바퀴가 같은 자리에서
# 같은 일을 하다 또 죽는 덫이 된다(암호 PDF 를 파이썬 AES 로 풀다 실제로 그랬다).
# 여기서 먼저 끊고 저장하면 한 바퀴에 조금씩이라도 반드시 앞으로 간다.
BUDGET = float(os.environ.get("MON_SECS", "110"))
PAUSE = 0.35


def get(url, timeout=40):
    # 회사 IR 의 PDF 이름에 일본어·빈칸이 그대로 있다(도와푸드 「2022年12月度 売上高速報（前期対比）.pdf」) — 주소로 쓰려면 퍼센트로 싼다
    url = urllib.parse.quote(url, safe=":/?&=%#+~@!$,;")
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                import gzip
                raw = gzip.decompress(raw)
            return raw
    except (urllib.error.HTTPError, urllib.error.URLError,
            TimeoutError, OSError, ValueError):
        return None


POPPLER_VER = 3      # 2: 표의 전년비 줄 전부(series)를 같이 담는다(11/23). 3: 두 단 표·첫 달 한 칸·두 길 메우기(12/15) — 최근 40일 공시를 한 번 다시 읽는다
REREAD = False


def load():
    global REREAD
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}, set(), {}
    REREAD = old.get("pp") != POPPLER_VER and bool(__import__("shutil").which("pdftotext"))
    by = old.get("codes") or {}
    done = set(old.get("done") or [])
    skip = old.get("skip") or {}
    if old.get("pv") != PARSE_VER:
        # **건너뛴 것도 같이 비운다.** 규칙이 넓어지면 전에 '표없음'으로 넘긴
        # 공시에서 이제 표가 나올 수 있는데, skip 을 남겨 두면 영영 안 본다.
        print(f"  뜯는 규칙이 바뀌었다(pv {old.get('pv')} -> {PARSE_VER})."
              f" 모아둔 값은 두고 본 공시·건너뛴 공시 기록을 비운다.")
        done, skip = set(), {}
    return by, done, skip


def save(by, done, skip):
    months = sum(len(v.get("months") or {}) for v in by.values())
    payload = {
        "pv": PARSE_VER,
        "pp": POPPLER_VER if __import__("shutil").which("pdftotext") else None,   # poppler 가 있는 곳에서 한 번 다시 읽었다는 표
        "source": "TDnet 월매출 공시 첨부 PDF — 표에서 직접 읽는다",
        "note": ("달 이름표 줄을 찾아 아래 줄의 값을 x 가 가장 가까운 이름표에 "
                 "붙인다. 붙일 이름표가 없으면 버린다. 암호가 걸렸거나 표가 "
                 "그림인 공시는 숫자 없이 지나간다."),
        "codes": by,
        "companies": len(by),
        "months": months,
        # 본 공시는 주소로 기억한다. 없으면 매 실행 수백 건을 다시 받는다.
        "done": sorted(done)[-30000:],
        # 뜯어도 아무것도 안 나온 공시. 다시 두드릴 이유가 없다.
        "skip": skip,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(OUT)
    return len(by), months


def merge(rec, got, doc, day):
    """읽어낸 달들을 회사 기록에 얹는다. **새 공시가 헌 값을 이긴다** —
    속보 뒤에 본보고를 내는 회사가 있어서(8237) 나중 것이 옳다.

    같은 공시를 다시 읽었으면 **그 공시가 냈던 달을 통째로 갈아치운다.**
    규칙이 바뀌어 예전에 잘못 담은 줄이 있으면 여기서 사라지고, 다시 못
    읽는 공시(첨부가 사라진 것)의 달은 건드리지 않으므로 잃지 않는다.
    """
    months = rec.setdefault("months", {})
    for k in [k for k, v in months.items() if v.get("doc") == doc]:
        del months[k]
    n = 0
    for r in got["rows"]:
        p = r["period"]
        cur = months.get(p)
        if cur and cur.get("day", "") > day:
            continue
        m = {"day": day, "doc": doc}
        for k in ("rev", "yoy", "unit", "metric"):
            if r.get(k) is not None:
                m[k] = r[k]
        months[p] = m
        n += 1
    # 표의 전년비 줄 전부(montable 의 series) — 어느 줄을 화면에 이을지는 빌드가 이력과 대조해 정한다(build.py 의 apply_series_match)
    ser = rec.setdefault("series", {})
    for lab, mm in (got.get("series") or {}).items():
        s0 = ser.setdefault(lab, {})
        for k in [k for k, v in s0.items() if v[1] == doc]:
            del s0[k]
        for p, v in mm.items():
            if p not in s0 or s0[p][2] <= day:
                s0[p] = [v, doc, day]
    rec["amount_label"] = got.get("amount_label") or rec.get("amount_label", "")
    rec["yoy_label"] = got.get("yoy_label") or rec.get("yoy_label", "")
    return n


def main():
    if "--probe" in sys.argv:
        want = sys.argv[sys.argv.index("--probe") + 1]
        rows = json.loads(SRC.read_text(encoding="utf-8"))["rows"]
        hit = [r for r in rows if r["code"] == want and r.get("doc")]
        for r in sorted(hit, key=lambda r: r["date"])[-2:]:
            print(f"── {r['date']} {r['title'][:50]}\n   {r['doc']}")
            data = get(r["doc"])
            if not data:
                print("   받기 실패"); continue
            if pdftext.is_encrypted(data):
                print("   암호가 걸려 있다"); continue
            for ln in pdftext.extract_lines(data, 4)[:24]:
                print("   |", ln[:120])
            got = montable.read(data, r["date"], title=r.get("title", ""), prefer_poppler=True)
            print("   ->", json.dumps(got, ensure_ascii=False)[:600] if got else "표를 못 읽었다")
        return

    try:
        rows = json.loads(SRC.read_text(encoding="utf-8"))["rows"]
    except (ValueError, OSError) as e:
        print(f"월매출 목록을 못 읽었다: {e}")
        return
    by, done, skip = load()
    # **판을 올린다고 미리 지우면 안 된다.** 예전에는 '다시 읽을 공시에서 온
    # 달'을 먼저 비웠는데, TDnet 첨부는 한 달쯤만 남으므로 그 사이 사라진
    # 공시의 달은 **영영 못 채운다** — 지워 놓고 받으러 가면 404 다.
    # 지금은 미리 안 지우고, 공시를 **실제로 다시 읽었을 때** 그 공시가 낸
    # 달만 통째로 갈아치운다(`merge`). 그러면 못 받은 공시의 달은 그대로 남고,
    # 새 규칙이 거절하게 된 줄은 그 공시를 읽는 순간 사라진다.

    # **시총 큰 회사부터** 본다. 화면이 시총 5,000억원 이상으로 열리므로 거기
    # 뜨는 회사가 먼저 채워져야 한다. 그다음이 새 공시다 — 첨부는 한 달쯤만
    # 남으므로 밀린 것은 늦게 보면 영영 못 받는다. 밀린 양이 이백여 건뿐이라
    # 몇 바퀴면 어차피 다 훑지만, 그 몇 바퀴 사이에 무엇이 먼저 보이느냐는
    # 다르다.
    try:
        caps = json.loads((HERE / "data" / "caps.json").read_text(encoding="utf-8"))
        caps = caps.get("caps", caps)
    except (ValueError, OSError):
        caps = {}
    if OUT != MAIN_OUT:                                   # 본 파일이 이미 읽은 공시는 건너뛴다
        try:
            m0 = json.loads(MAIN_OUT.read_text(encoding="utf-8"))
            done |= set(m0.get("done") or [])
            skip = {**(m0.get("skip") or {}), **skip}
        except (OSError, ValueError):
            pass
    # **poppler 로 바꾼 뒤 한 번, 아직 받을 수 있는 최근 40일 공시만 다시 읽는다**(11/22). 규칙 판(PARSE_VER)을 올리면
    # 이미 사라진 옛 공시 수천 건을 다시 두드리게 된다. 다시 읽으면 그 공시가 낸 달만 갈아치우므로(merge) 틀렸던 값이 고쳐진다.
    global REREAD
    if REREAD:
        from datetime import date as _d0, timedelta as _td0
        cut0 = (_d0.today() - _td0(days=40)).isoformat()
        again = {r["doc"] for r in rows if r.get("doc") and (r.get("date") or "") >= cut0}
        n0 = len(again & (done | set(skip)))
        done -= again
        skip = {k: v for k, v in skip.items() if k not in again}
        print(f"  poppler 로 바꿔 최근 40일 공시 {n0}건을 다시 읽는다.")
    if RECENT_DAYS:
        from datetime import date as _d, timedelta as _td
        cut = (_d.today() - _td(days=RECENT_DAYS)).isoformat()
        rows = [r for r in rows if (r.get("date") or "") >= cut]
    todo = [r for r in rows
            if r.get("doc") and r["doc"] not in done and r["doc"] not in skip]
    todo.sort(key=lambda r: (-(caps.get("jp:" + r["code"]) or 0), r["date"]),
              reverse=False)
    print(f"월매출 공시 {len(rows)}건 · 아직 안 뜯은 것 {len(todo)}건 "
          f"· 이번에 {min(len(todo), PER_RUN)}건")

    read = got_n = miss = enc = fail = 0
    until = time.time() + BUDGET
    for r in todo[:PER_RUN]:
        if time.time() > until:
            print(f"  시간이 찼다({BUDGET:.0f}초). 여기까지 담고 다음 바퀴에 잇는다.")
            break
        data = get(r["doc"])
        time.sleep(PAUSE)
        if not data:
            fail += 1
            continue
        done.add(r["doc"])
        # **암호가 걸렸다고 건너뛰지 않는다.** 실측해 보니 열넷이 전부 표준
        # 보안 핸들러에 빈 사용자 암호였다(권한 잠금만 걸어 둔 것) — pdfcrypt
        # 가 규격대로 연다. 그래도 안 열리면 그때 '암호'로 적는다.
        try:
            got = montable.read(data, r["date"], title=r.get("title", ""), prefer_poppler=True)
        except Exception as e:                      # noqa: BLE001
            # 깨진 PDF 하나가 실행 전체를 죽이지 않게 한다.
            print(f"  ! {r['code']} {type(e).__name__}: {e}")
            skip[r["doc"]] = "터짐"
            continue
        read += 1
        if got and not got.get("rows") and got.get("series"):
            # 화면에 바로 쓸 줄은 없지만 전년비 줄이 있다(이온 — 자회사별 표). 줄만 담는다.
            rec = by.setdefault(r["code"], {"name": r.get("name", "")})
            merge(rec, got, r["doc"], r["date"])
            got_n += 0
            continue
        if not got:
            # **'암호'와 '표가 없다'를 가른다.** 암호가 걸렸다고 곧장 그렇게
            # 적었더니, 멀쩡히 열린 공시(마쓰이증권의 매매실적·호시노리조트의
            # 객실가동률)까지 암호로 셌다. 열쇠가 듣지 않아 글자가 안 나올
            # 때만 암호다 — 아니면 열리긴 열렸는데 쓸 표가 없는 것이다.
            try:
                opened = len(pdftext.extract_text(data, 4)) > 40
            except Exception:                   # noqa: BLE001
                opened = False
            if not opened and pdftext.is_encrypted(data):
                enc += 1
                skip[r["doc"]] = "암호"
            else:
                miss += 1
                skip[r["doc"]] = "표없음"
            continue
        rec = by.setdefault(r["code"], {"name": r.get("name", "")})
        got_n += merge(rec, got, r["doc"], r["date"])
        if read % 20 == 0:
            save(by, done, skip)

    n_co, n_mo = save(by, done, skip)
    print(f"  읽음 {read} · 표를 찾음 {read - miss} · 못 찾음 {miss} "
          f"· 암호 {enc} · 받기실패 {fail} · 이번에 담은 달 {got_n}")
    print(f"  쌓인 것: {n_co}개사 · {n_mo}개월")


if __name__ == "__main__":
    main()
