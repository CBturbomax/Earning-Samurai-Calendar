# -*- coding: utf-8 -*-
"""
일본·홍콩·한국 시가총액 수집 — 출처: Yahoo Finance quote API

나스닥은 미국 시총을 같이 주지만 닛케이·HKEXnews 는 안 준다. 시총이 없으면
규모 필터가 반쪽이 된다 — 하루 800건씩 쏟아지는 캘린더에서 큰 회사만 골라볼 수가 없다.

야후는 한 번에 수십 종목을 묶어 물어볼 수 있어서, 종목이 수천 개여도 요청 수십 번이면 끝난다.
다만 그냥 부르면 401 이고 쿠키와 crumb 을 먼저 받아야 한다.

시총은 **현지 통화**로 온다(도요타는 엔, 텐센트는 홍콩달러). 미국 시총과 나란히
비교하려면 달러로 맞춰야 하므로 환율도 같이 받아 환산한다. 환율을 못 받으면
그 통화 종목은 통째로 버린다 — 엔 금액을 달러로 착각해 담으면 시총이 150배로
부풀어 필터가 거꾸로 동작한다.

한국(12/9)도 받는다 — earnings_kr.json 의 companies(kr_pack.py 가 만든다)를 코스피 `코드.KS`·코스닥 `코드.KQ` 로.

결과: data/caps.json   {"jp:7203": 250.5, "hk:00700": 480.2, "kr:005930": 400.1}  (십억 달러)
"""
import json
import re
import sys
import time
import http.client
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

from markets import NASDAQ_UA

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
HERE = Path(__file__).parent
OUT = HERE / "data" / "caps.json"

QUOTE = "https://query1.finance.yahoo.com/v7/finance/quote"
CRUMB_URL = "https://query1.finance.yahoo.com/v1/test/getcrumb"
COOKIE_URL = "https://fc.yahoo.com"

BATCH = 50            # 한 번에 물어볼 종목 수
BACKOFF = (0, 10, 30, 90)
GIVE_UP_AFTER = 3     # 연속 실패가 이어지면 접는다

_opener = None
_crumb = ""


class Throttled(Exception):
    pass


def bootstrap():
    """쿠키를 받고 crumb 을 얻는다. 이게 없으면 야후는 401 을 준다."""
    global _opener, _crumb
    _opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    _opener.addheaders = [("User-Agent", UA), ("Accept", "*/*")]
    try:
        _opener.open(COOKIE_URL, timeout=30).read()
    except Exception:
        pass                                   # 쿠키만 심으면 되고 본문은 필요 없다
    with _opener.open(CRUMB_URL, timeout=30) as r:
        _crumb = r.read().decode("utf-8", "replace").strip()
    if not _crumb or len(_crumb) > 40 or "<" in _crumb:
        raise Throttled(f"crumb 을 못 받았다: {_crumb[:60]!r}")
    print(f"  crumb 확보 ({len(_crumb)}자)")


def fetch(symbols):
    """한 묶음치 시세를 받는다. 401 이면 crumb 이 죽은 것이라 다시 받아 재시도한다."""
    url = QUOTE + "?" + urllib.parse.urlencode(
        {"symbols": ",".join(symbols), "crumb": _crumb})
    for wait in BACKOFF:
        if wait:
            print(f"    {wait}s 대기 후 재시도", file=sys.stderr, flush=True)
            time.sleep(wait)
        try:
            with _opener.open(url, timeout=40) as r:
                body = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                print("    crumb 만료 — 다시 받는다", file=sys.stderr, flush=True)
                try:
                    bootstrap()
                    url = QUOTE + "?" + urllib.parse.urlencode(
                        {"symbols": ",".join(symbols), "crumb": _crumb})
                except Exception as e2:
                    print(f"    재발급 실패 ({e2})", file=sys.stderr, flush=True)
            else:
                print(f"    HTTP {e.code}", file=sys.stderr, flush=True)
            continue
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as e:
            print(f"    응답 이상 ({e})", file=sys.stderr, flush=True)
            continue

        res = (body.get("quoteResponse") or {}).get("result")
        if res is None:
            print(f"    quoteResponse 없음: {str(body)[:150]}", file=sys.stderr, flush=True)
            continue
        return res
    raise Throttled(f"{symbols[0]} 외 {len(symbols)-1}종목: 유효 응답 실패")


def fx_rates(currencies):
    """통화별 '1달러 = ?' 환율. USD 는 1."""
    want = sorted(c for c in currencies if c and c != "USD")
    if not want:
        return {"USD": 1.0}
    rows = fetch([c + "=X" for c in want])
    out = {"USD": 1.0}
    for r in rows:
        sym = (r.get("symbol") or "").replace("=X", "")
        if len(sym) == 6 and sym.startswith("USD"):     # 야후가 같은 것을 가끔 'USDJPY=X' 로 돌려준다 — 그때마다 엔 환율이 빠져 일본 1,716곳의 연간 표가 사라졌다(12/24)
            sym = sym[3:]
        px = r.get("regularMarketPrice")
        if sym and isinstance(px, (int, float)) and px > 0:
            out[sym] = float(px)
    missing = [c for c in want if c not in out]
    if missing:
        # 환율을 모르는 통화는 아예 버린다. 엔 금액을 달러로 담으면
        # 시총이 150배로 부풀어 필터가 거꾸로 돈다.
        print(f"  ! 환율을 못 받은 통화: {missing} — 이 통화 종목은 버린다", file=sys.stderr)
    print("  환율:", {k: round(v, 2) for k, v in out.items()})
    return out


def symbols_for(market, codes):
    """야후 표기로 바꾼다. 일본은 7203.T, 홍콩은 0700.HK (앞의 0을 4자리로 맞춘다)."""
    out = {}
    for c in codes:
        if market == "jp":
            out[f"{c}.T"] = c
        else:
            digits = re.sub(r"\D", "", c)
            if not digits:
                continue
            out[f"{int(digits):04d}.HK"] = c
    return out


def load_codes(market, filename):
    p = HERE / "data" / filename
    if not p.exists():
        print(f"  {filename} 없음 — 건너뛴다")
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    codes = sorted({r["code"] for r in d.get("rows", []) if r.get("code")})
    print(f"  {market}: 종목 {len(codes):,}개")
    return symbols_for(market, codes)


def load_codes_kr():
    """한국 — earnings_kr.json 의 companies(+ rows). 거래소(mkt)로 접미사를 가른다: KOSPI → .KS, KOSDAQ → .KQ.
    거래소를 모르는 회사는 건너뛴다(엉뚱한 시장의 시세를 담지 않게)."""
    p = HERE / "data" / "earnings_kr.json"
    if not p.exists():
        print("  earnings_kr.json 없음 — 건너뛴다")
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    mkt = {c: (v or {}).get("mkt", "") for c, v in (d.get("companies") or {}).items()}
    for r in d.get("rows", []):
        if r.get("code"):
            mkt.setdefault(r["code"], r.get("market", ""))
    suf = {"KOSPI": ".KS", "KOSDAQ": ".KQ"}
    out = {f"{c}{suf[m]}": c for c, m in mkt.items() if m in suf}
    print(f"  kr: 종목 {len(out):,}개" + (f" (거래소 몰라 건너뜀 {len(mkt) - len(out)})" if len(out) < len(mkt) else ""))
    return out


NASDAQ_SCREENER = ("https://api.nasdaq.com/api/screener/stocks"
                   "?tableonly=true&limit=10000&download=true")


def us_sectors():
    """미국 업종. 나스닥 스크리너가 전 종목을 한 번에 준다.

    실적 캘린더 API 는 업종을 안 주는데, 같은 나스닥의 스크리너에는 들어 있다.
    요청 한 번이면 끝나므로 시총 받는 김에 같이 받아둔다.
    """
    req = urllib.request.Request(NASDAQ_SCREENER, headers={
        "User-Agent": NASDAQ_UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        print(f"  ! 미국 업종 실패: {e}", file=sys.stderr)
        return {}
    rows = (((body.get("data") or {}).get("table") or {}).get("rows")
            or (body.get("data") or {}).get("rows") or [])
    out = {}
    for r in rows:
        sym = (r.get("symbol") or "").strip().upper()
        sec = (r.get("sector") or "").strip()
        if sym and sec and sec.lower() not in ("", "n/a", "miscellaneous"):
            out["us:" + sym] = sec
        # 세부 업종 — 은행·리츠를 가르는 데 쓴다(markets.excluded). 'Finance' 로는
        # 보험·증권까지 섞여 못 가른다.
        ind = (r.get("industry") or "").strip()
        if sym and ind:
            US_INDUSTRIES["us:" + sym] = ind
    print(f"  미국 업종 {len(out):,}종목 · 세부 업종 {len(US_INDUSTRIES):,} (전체 {len(rows):,}행)")
    return out


US_INDUSTRIES = {}


PROFILE = ("https://query1.finance.yahoo.com/v10/finance/quoteSummary/"
           "{sym}?modules=assetProfile&crumb={crumb}")


def asset_profile(symbol):
    """Yahoo quoteSummary 의 assetProfile 한 건.

    월차 수집기가 일본 300여 회사의 **공식 홈페이지 URL**을 처음 한 번만
    알아낼 때도 쓴다. bootstrap()을 이미 불렀다면 그 세션을 그대로 쓰고,
    아니면 여기서 한 번 만든다.
    """
    global _opener, _crumb
    if _opener is None or not _crumb:
        bootstrap()
    url = PROFILE.format(sym=urllib.parse.quote(symbol),
                         crumb=urllib.parse.quote(_crumb))
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json"})
    with _opener.open(req, timeout=30) as r:
        body = json.loads(r.read().decode("utf-8", "replace"))
    res = (body.get("quoteSummary") or {}).get("result") or []
    return (res[0].get("assetProfile") or {}) if res else {}


# 한 번 실행에 새로 받을 홍콩 업종 수. 종목당 한 번씩 물어야 해서 느리다.
# 업종은 잘 안 바뀌므로 한 번 받으면 계속 쓰고, 새 종목만 조금씩 채운다.
HK_SECTOR_PER_RUN = 250


HK_INDUSTRIES = {}


def hk_sectors(codes, known, known_ind=None):
    """홍콩 업종. 야후는 종목당 하나씩만 물을 수 있어서 조금씩 채워 나간다.

    HKEXnews 도 나스닥 스크리너 같은 목록을 안 준다. 종목당 요청이라 느리지만
    업종은 잘 바뀌지 않으니 이미 받은 건 건너뛰고 새 종목만 받는다.
    """
    # 업종은 있어도 세부 업종(은행·리츠 가르기용)이 없는 종목도 다시 묻는다.
    known_ind = known_ind or {}
    todo = [c for c in codes if "hk:" + c not in known
            or "hk:" + c not in known_ind][:HK_SECTOR_PER_RUN]
    if not todo:
        print("  홍콩 업종: 새로 받을 종목 없음")
        return {}
    out = {}
    for i, code in enumerate(todo):
        sym = f"{int(re.sub(r'[^0-9]', '', code)):04d}.HK"
        try:
            req = urllib.request.Request(
                PROFILE.format(sym=sym, crumb=urllib.parse.quote(_crumb)),
                headers={"User-Agent": UA, "Accept": "application/json"})
            with _opener.open(req, timeout=30) as r:
                body = json.loads(r.read().decode("utf-8", "replace"))
            res = ((body.get("quoteSummary") or {}).get("result") or [{}])[0]
            prof = res.get("assetProfile") or {}
            sec = (prof.get("sector") or "").strip()
            if sec:
                out["hk:" + code] = sec
            HK_INDUSTRIES["hk:" + code] = (prof.get("industry") or "").strip() or "-"
        except Exception:
            pass                                   # 한 종목 실패가 전체를 멈추지 않는다
        if i % 50 == 49:
            print(f"    홍콩 업종 {i+1}/{len(todo)} (확보 {len(out)})", flush=True)
        time.sleep(0.4)
    print(f"  홍콩 업종 {len(out):,}종목 추가 (남은 종목은 다음 실행에서)")
    return out


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bootstrap()

    todo = {}                                  # 야후심볼 -> (시장, 원래코드)
    # 일본은 TDnet 발표 완료분(earnings_jp_past.json)도 캘린더에 오른다.
    # 여기 빠지면 그 종목만 시총이 없어 정렬 끝으로 밀리고 규모 필터도 못 잰다.
    for mkt, fn in [("jp", "earnings.json"), ("jp", "earnings_jp_past.json"),
                    ("jp", "earnings_jp_sched.json"), ("hk", "earnings_hk.json")]:
        for sym, code in load_codes(mkt, fn).items():
            todo[sym] = (mkt, code)
    for sym, code in load_codes_kr().items():
        todo[sym] = ("kr", code)

    # 월차 전용 종목도 시총이 있어야 **일본 월차 화면을 진짜 시총순**으로
    # 정렬할 수 있다. 실적 캘린더에 아직 안 오른 신규/반기 종목이 월차에는
    # 먼저 잡힐 수 있으므로 seed universe 도 시총 대상에 합친다.
    up = HERE / "data" / "monthly_universe_jp.json"
    if up.exists():
        try:
            u = json.loads(up.read_text(encoding="utf-8"))
            for code in u.get("codes") or []:
                todo[f"{code}.T"] = ("jp", code)
            print(f"  jp 월차 universe {len(u.get('codes') or []):,}종목을 시총 대상에 추가")
        except (ValueError, OSError) as e:
            print(f"  ! monthly_universe_jp.json 읽기 실패: {e}", file=sys.stderr)

    if not todo:
        print("받을 종목이 없다.")
        return

    syms = sorted(todo)
    raw, streak, failed = [], 0, 0
    for i in range(0, len(syms), BATCH):
        chunk = syms[i:i + BATCH]
        try:
            rows = fetch(chunk)
        except Throttled as e:
            failed += len(chunk)
            streak += 1
            print(f"  실패: {e}", file=sys.stderr, flush=True)
            if streak >= GIVE_UP_AFTER:
                print("연속 실패 — 여기서 멈춘다. 받은 만큼만 저장한다.",
                      file=sys.stderr, flush=True)
                break
        else:
            streak = 0
            raw += rows
            print(f"  {i+len(chunk):>5}/{len(syms)}  누적 {len(raw):,}건", flush=True)
        time.sleep(1.0)

    # 큰 묶음이 통째로 실패하면 그 안의 멀쩡한 종목까지 같이 빠진다.
    # 아직 답을 못 받은 종목만 작은 묶음으로 한 번 더 물어본다.
    seen = {r.get("symbol") for r in raw}
    retry = [s for s in syms if s not in seen]
    if retry:
        print(f"  답이 안 온 {len(retry)}종목을 작은 묶음으로 다시 물어본다")
        for i in range(0, len(retry), 10):
            try:
                raw += fetch(retry[i:i + 10])
            except Throttled as e:
                print(f"    재시도 실패: {e}", file=sys.stderr, flush=True)
            time.sleep(1.0)

    # 시총에 쓰는 통화 + 연간 표가 재무 통화를 원화로 옮길 때 쓰는 통화(유로로 보고하는
    # 매그넘·페로비알, 파운드의 유니레버·디아지오…). 없으면 build.py 가 그 종목 표를 못 낸다.
    rates = fx_rates({r.get("currency") for r in raw} | {
        "EUR", "GBP", "CHF", "CAD", "AUD", "DKK", "SEK", "NOK", "BRL", "MXN",
        "INR", "KRW", "TWD", "SGD", "ZAR", "ILS", "CLP", "COP", "PEN", "ARS", "TRY", "IDR"})

    # **이미 받아둔 시총을 이어 쓴다.** 예전에는 매 실행 처음부터 새로 만들었다.
    # 그러면 이번에 실패한 묶음의 종목들은 지난번에 잘 받아 뒀어도 통째로 사라진다.
    # 실제로 그렇게 80종목이 비었고, 그중에 히로세전기(시총 8,800억엔)·SHOEI·
    # 청산상사가 있었다. 규모 필터에서 조용히 빠지는 회사가 생기면 안 된다.
    old_caps = {}
    if OUT.exists():
        try:
            old_caps = json.loads(OUT.read_text(encoding="utf-8")).get("caps", {})
        except (ValueError, OSError):
            pass

    caps, skipped = dict(old_caps), 0
    fresh = 0
    for r in raw:
        sym = r.get("symbol") or ""
        if sym not in todo:
            continue
        mkt, code = todo[sym]
        cap, cur = r.get("marketCap"), r.get("currency")
        if not isinstance(cap, (int, float)) or cap <= 0 or cur not in rates:
            skipped += 1
            continue
        caps[f"{mkt}:{code}"] = round(cap / rates[cur] / 1e9, 3)
        fresh += 1

    # 업종은 이미 받아둔 것을 이어 쓴다. 홍콩은 종목당 요청이라 한 번에 다 못 받는다.
    known, known_ind = {}, {}
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8"))
            known, known_ind = prev.get("sectors", {}), prev.get("industries", {})
        except (ValueError, OSError):
            pass
    sectors = dict(known)
    sectors.update(us_sectors())
    hk_codes = sorted({c for s, (m, c) in todo.items() if m == "hk"})
    sectors.update(hk_sectors(hk_codes, sectors, known_ind))
    industries = dict(known_ind)
    industries.update(US_INDUSTRIES)
    industries.update(HK_INDUSTRIES)
    from markets import IND_FIX
    industries.update(IND_FIX)

    payload = {
        "source": "Yahoo Finance (시총·홍콩 업종) + Nasdaq screener (미국 업종)",
        "note": "십억 달러 단위. 현지 통화 시총을 당일 환율로 환산한 값이라 어림값이다.",
        "rates": {k: round(v, 4) for k, v in rates.items()},
        "count": len(caps),
        "caps": caps,
        "sectors": sectors,
        # 세부 업종(나스닥 industry · 야후 industry). 은행·리츠를 빼는 데 쓴다.
        "industries": industries,
    }
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(OUT)

    # 지금 캘린더에 없는 종목은 들고 있어 봐야 무겁기만 하다. 다만 이번에 못 받은
    # 종목은 남긴다 — 그게 위에서 말한 '조용히 사라지는' 사고를 막는 부분이다.
    live = {f"{m}:{c}" for m, c in todo.values()}
    caps = {k: v for k, v in caps.items() if k in live}

    missing = sorted(live - set(caps))

    print(f"\n시총 {len(caps):,}종목 -> {OUT} (이번에 새로 받은 것 {fresh:,})")
    if missing:
        print(f"  아직 시총을 못 받은 종목 {len(missing):,}개: {missing[:12]}")
    if skipped:
        print(f"  시총·통화를 못 읽어 건너뛴 종목 {skipped:,}개")
    if failed:
        print(f"  요청 실패로 못 받은 종목 {failed:,}개 (다시 돌리면 채워진다)")
    big = sorted(caps.items(), key=lambda kv: -kv[1])[:5]
    print("  상위:", [(k, f"{v:,.0f}B") for k, v in big])


if __name__ == "__main__":
    main()
