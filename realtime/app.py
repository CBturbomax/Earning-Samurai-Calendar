"""어닝사무라이 실시간 서버 — 공시가 뜨면 몇 초 안에 텔레그램과 사이트로.

회원님: "실적 뜨자마자 바로 텔레로 쏴주고, 사이트에도 바로바로." GitHub Actions 는
예약 실행이 밀리고 사이트를 다시 만들어 배포해야 해서 수십 분이 걸렸다. 이 서버는
Railway 에서 24시간 돌며 원본을 몇 초마다 직접 본다.

  미국  SEC '최신 공시' 피드(8-K, Item 2.02) 2초마다 → 보도자료 손익 표(pr_table)
  일본  TDnet 오늘 목록 첫 쪽 3초마다 → 결산단신 XBRL(scrape_fin_jp 의 읽기 함수)
  홍콩  HKEXnews 오늘 실적 공시 10초마다 → 알림(숫자는 PDF 라 사이트 쪽 수집이 맡는다)

새 실적 → 숫자 · 차트(매출·성장률 / 마진 / 사업부별) → 텔레그램 앨범 → 사이트
(`/stream` SSE 로 열린 화면에 바로 밀어 넣고, `/api/live` 로 처음 열 때 받는다).

이력(지난 분기들)은 사이트가 이미 가진 것을 쓴다 — GitHub Pages 의 index.html 에
실린 payload 와 data/*.json 을 20분마다 다시 받는다. 계산 규칙은 기존 수집기 함수를
그대로 불러 쓴다(같은 판단을 두 군데 적으면 반드시 갈라진다).

시각은 넷을 남긴다 — 공개(published) · 감지(detected) · 텔레그램(tg) · 사이트(site).
`/api/stats` 가 소스별 지연을 보여준다.
"""
import collections
import gzip
import hashlib
import html
import http.client
from email.utils import parsedate_to_datetime
import io
import json
import os
import pickle
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pr_table                    # noqa: E402
import scrape_fin_jp as fj         # noqa: E402
import scrape_hk as hk             # noqa: E402
import scrape_live_us as lu        # noqa: E402
import scrape_fin_intl as fi       # noqa: E402
import scrape_jp_tdnet as jt       # noqa: E402
import montable                    # noqa: E402
import pdftext                     # noqa: E402
from markets import excluded, blocked, hk_too_small, unsplit, ETF_TITLE   # noqa: E402

import brief                       # noqa: E402
import keep                        # noqa: E402
import kv                          # noqa: E402
# charts(matplotlib, 약 47MB)는 브라우저 그림이 실패할 때만 쓰는 예비 — 그때 불러온다(11/28).
import pack                        # noqa: E402
import shot                        # noqa: E402

DATA = Path(os.environ.get("DATA_DIR", "/data"))
DATA.mkdir(parents=True, exist_ok=True)
TG_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
SEC_UA = os.environ.get("SEC_UA", "Earning Samurai Calendar (cbpark@wisdomasset.co.kr)")
SITE = os.environ.get("SITE_URL", "https://cbturbomax.github.io/Earning-Samurai-Calendar/")
RAW = "https://raw.githubusercontent.com/CBturbomax/Earning-Samurai-Calendar/main/data/"
PORT = int(os.environ.get("PORT", "8080"))
US_EVERY = float(os.environ.get("US_EVERY", "4"))
JP_EVERY = float(os.environ.get("JP_EVERY", "3"))
HK_EVERY = float(os.environ.get("HK_EVERY", "10"))
OFF_EVERY = float(os.environ.get("OFF_EVERY", "30"))
# 회사별 자료·장부는 메모리가 아니라 이 임시 파일에(kv.py, 12/29). 켤 때 새로 만든다
DB = kv.DB(os.environ.get("KV_PATH") or os.path.join(tempfile.gettempdir(), f"samurai-{PORT}.db"))
# 공시 창구가 여는 시간(현지, 평일). 그 밖에는 OFF_EVERY 로 느슨하게 본다 — 하루 3분의 2가 밤·주말인데도 2~4초마다
# 묻고 있었다(11/28). 창 밖에 나온 공시도 놓치지 않는다 — 몇십 초 늦게 볼 뿐.
OPEN_HOURS = {"us": (6, 22), "jp": (7, 22), "hk": (6, 24)}


def pace(base, mkt):
    tz = {"us": ET, "jp": JST, "hk": HKT}[mkt]
    now = datetime.now(tz)
    a, b = OPEN_HOURS[mkt]
    return base if now.weekday() < 5 and a <= now.hour < b else max(base, OFF_EVERY)
HIST_GAP = float(os.environ.get("HIST_GAP", "600"))   # 사이트 이력 다시 받기 최소 간격(초)
QUIET = os.environ.get("QUIET_START", "1") == "1"   # 켤 때 이미 떠 있던 공시는 알리지 않는다
# 다만 막 뜬 것(재배포 중에 나온 공시)까지 삼키면 안 된다 — 이 분 안의 것은 그대로 알린다.
# 같은 공시를 두 번 보내는 것은 events.json(볼륨)의 id 로 막힌다.
QUIET_MIN = int(os.environ.get("QUIET_MIN", "720"))   # 켤 때 지난 12시간 공시를 다시 본다 — 보낸 것은 S·TGDAY 가 거른다(11/03: 페라리처럼 못 잡은 건 늦게라도 보낸다)


def stale(t):
    """켤 때 건너뛸 만큼 오래된 공시인가. t: 시간대가 붙은 datetime."""
    return QUIET and (datetime.now(timezone.utc) - t).total_seconds() > QUIET_MIN * 60

ET, JST, KST, HKT = (ZoneInfo("America/New_York"), ZoneInfo("Asia/Tokyo"),
                     ZoneInfo("Asia/Seoul"), ZoneInfo("Asia/Hong_Kong"))
FLAG = {"us": "🇺🇸", "jp": "🇯🇵", "hk": "🇭🇰"}
CUR_SIGN = {"USD": "$", "JPY": "¥", "HKD": "HK$", "CNY": "¥", "EUR": "€", "GBP": "£"}


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


LOGS = []
brief.LOG = lambda *a: log(*a)


# 무엇이 밖으로 나가나(12/02 — Railway Egress 하루 1.6GB 의 정체 찾기). 외부 요청 수·받은 양은 호스트별, 우리가 내보낸 양은 주소별.
NET = collections.Counter()
NET_T0 = time.time()
_urlopen_raw = keep.wrap(urllib.request.urlopen)                 # 자주 가는 곳은 연결을 이어 쓴다


def _urlopen_counted(req, *a, **k):
    try:
        u = req.full_url if hasattr(req, "full_url") else str(req)
        host = urllib.parse.urlparse(u).hostname or "?"
        NET["req " + host] += 1
        if getattr(req, "data", None):
            NET["out " + host] += len(req.data)
    except Exception:                                            # noqa: BLE001
        host = "?"
    r = _urlopen_raw(req, *a, **k)
    try:
        NET["in " + host] += int(r.headers.get("Content-Length") or 0)
    except Exception:                                            # noqa: BLE001
        pass
    return r


urllib.request.urlopen = _urlopen_counted


def log(*a):
    line = " ".join(str(x) for x in (datetime.now(KST).strftime("%m-%d %H:%M:%S"),) + a)
    print(line, flush=True)
    LOGS.append(line[:1500])
    del LOGS[:-300]


def put_file(path, text):
    """장부 쓰기 — 옆에 다 쓴 뒤 이름을 바꾼다. 곧바로 덮어쓰면 디스크가 차거나(12/02) 쓰는 중에 꺼졌을 때 파일이 잘리고,
    다음에 켤 때 말없이 빈 장부(보낸 기록·옛 결산 이력)로 시작한다(12/24). 못 써도 알림은 가야 하니 멈추지 않고 적어만 둔다.
    text 는 글이거나, 조금씩 나오는 바이트(kv.chunks) — 큰 장부는 통째로 메모리에 올리지 않고 이어서 쓴다(12/29)."""
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "wb") as f:
            for b in [text.encode("utf-8")] if isinstance(text, str) else text:
                f.write(b)
        os.replace(tmp, path)
        return True
    except OSError as e:
        log("장부 저장 실패", path.name, e)
        return False
    finally:
        tmp.unlink(missing_ok=True)                              # 다 썼으면 이미 이름이 바뀌어 없다


LATER, LATER_LOCK = {}, threading.Lock()


def put_later(path, lock, make):
    """큰 장부는 20초 묶음으로 쓴다 — 한 줄 고칠 때마다 6MB 를 통째로 다시 쓰던 것(12/29). 꺼질 때는 on_term 이 put_now() 로 바로 쓴다.
    lock: 장부를 고칠 때 쥐는 잠금. make(): 그때의 내용(글이나 바이트 조각들)."""
    with LATER_LOCK:
        if path in LATER:
            return
        LATER[path] = (lock, make)
    t = threading.Timer(20, put_now, (path,))
    t.daemon = True
    t.start()


def put_now(path=None):
    for p in [path] if path else list(LATER):
        with LATER_LOCK:
            job = LATER.pop(p, None)
        if job:
            with job[0]:
                put_file(p, job[1]())


# **SEC 는 IP 하나에 초당 10건을 넘으면 10분쯤 막는다.** 이 서버 안의 여러 일(8-K 피드 2초 · 6-K 확인 · 보도자료 받기 · 전년 수치 ·
# 옛 이력 메우기)이 저마다 SEC 를 두드려 한도를 넘었고, 막히자 피드가 5초마다 열두 쪽을 다시 받아 **막힘이 풀리지 않았다** —
# 11/03 밤 8-K·6-K 를 하나도 못 받았다(페라리·그랩). 프로세스 전체의 SEC 요청을 여기 한 곳에서 초당 5건으로 묶는다.
_SEC_GATE = threading.Lock()
_SEC_LAST = [0.0]
_urlopen0 = urllib.request.urlopen


SEC_TROUBLE = [0.0]                                   # 마지막으로 SEC 가 막히거나 시간을 넘긴 때 — 옛 이력 메우기는 그 뒤 30분 쉰다


def _urlopen_paced(req, *a, **k):
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    if "sec.gov" not in url:
        return _urlopen0(req, *a, **k)
    with _SEC_GATE:
        w = 0.34 - (time.time() - _SEC_LAST[0])          # 초당 3건 — 5건에서도 IP 가 느려지며 시간 초과가 이어졌다(11/04)
        if w > 0:
            time.sleep(w)
        _SEC_LAST[0] = time.time()
    try:
        return _urlopen0(req, *a, **k)
    except Exception as e:                                # noqa: BLE001
        if "429" in str(e) or "timed out" in str(e):
            SEC_TROUBLE[0] = time.time()
        raise


def sec_busy():
    """SEC 가 최근 30분 안에 막히거나 느려졌나 — 옛 이력 메우기(급하지 않은 일)는 그동안 SEC 를 안 두드린다."""
    return time.time() - SEC_TROUBLE[0] < 1800


urllib.request.urlopen = _urlopen_paced


def http_get(url, ua=None, timeout=20, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": ua or SEC_UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
    return b if binary else b.decode("utf-8", "replace")


# ── 이력 ──────────────────────────────────────────────────────────────────
class History:
    """사이트가 가진 것 — 종목 이름·시총·지난 분기·사업부. 20분마다 새로."""

    FILES = ("financials.json", "financials_intl.json", "financials_intl_new.json", "financials_jp.json",
             "caps.json", "earnings_us.json", "earnings_us_fpi.json", "guidance_hist_jp.json", "segments_jp.json",
             "blocked.json")                                     # 회원님 영구 제외 목록 — 바꿔도 서버 재배포 없이 10분 안에 먹는다(12/7)

    def __init__(self):
        self.lock = threading.Lock()
        self.D = {"fin": {}, "seg": {}}
        self.rows_by_key = {}
        self.ind = {}
        self.ts = 0
        self.html = False                                        # 화면 틀을 받아 두었나 — 틀(약 400KB)은 page() 가 디스크에서 꺼낸다
        self.groups = {}                                         # 묶음 이름 -> kv.Packed

    def group(self, g):
        if g not in self.groups:
            self.groups[g] = kv.Packed(kv.Raw(DB, g))
        return self.groups[g]

    def page(self):
        return tuple(DB.q("SELECT v FROM kv WHERE g='page' AND k=?", (k,))[0][0].decode("utf-8") for k in ("head", "tail"))

    def refresh(self):
        """받기·풀기·견주기는 자식 프로세스가 하고(pack.child_refresh), 바뀐 회사만 디스크(kv.py)에 적는다. 여기로는 작은 것만 온다."""
        local = bool(os.environ.get("HISTORY_LOCAL"))            # 시험용 — 저장소의 index.html
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("pack.py")), "refresh", DB.path, str(ROOT) if local else SITE, str(ROOT),
                            "" if local else RAW, *self.FILES], capture_output=True, timeout=900)
        if r.returncode:
            raise RuntimeError("pack.py " + r.stderr.decode("utf-8", "replace")[-300:])
        got = pickle.loads(r.stdout)
        del r
        for a in got["log"]:
            log(*a)
        NET.update(got["net"])
        lu._FIN, lu._INTL, lu._META = self.group("FIN"), self.group("INTL")._raw, (self.group("SECT"), self.group("IND"))   # sec_prior · _skip 이 찾아보는 자리
        self.ind = self.group("IND")
        d = got["D"]
        if d:
            packed = set(d["packed"])
            D = {k: self.group("D:" + k) if k in packed else d["plain"][k] for k in d["order"]}
            try:
                site_mon_alerts(d["mon"], D)
            except Exception:                                    # noqa: BLE001
                log("사이트 월차 알림 실패", traceback.format_exc(limit=1))
            with self.lock:
                self.D, self.html = D, True
                self.rows_by_key = self.group("D:rows")
        self.ts = time.time()
        import gc
        gc.collect()
        malloc_trim()
        drop_file_cache()
        log(f"이력 새로: 종목 {len(self.rows_by_key):,} · 실적 {len(self.D.get('fin', {})):,}")

    def caps(self, mkt):
        """{종목 열쇠: 시총(십억, 가장 큰 줄)} — 그 시장 전부. 부를 때 한 번 훑는다."""
        return {k: max((r[11] or 0) for r in rs) for k, rs in self.rows_by_key.items() if k.startswith(mkt) and rs}

    def row(self, key, day=None):
        """그 종목의 캘린더 줄 — 날짜가 가장 가까운 것."""
        rs = self.rows_by_key.get(key) or []
        if not rs:
            return None
        if not day:
            return rs[-1]
        return min(rs, key=lambda r: abs((date.fromisoformat(r[0]) - date.fromisoformat(day)).days))

    def skip(self, mkt, code, name):
        if blocked(mkt, code):                     # 회원님이 영원히 빼라고 한 회사(data/blocked.json, 12/3)
            return True
        # 일본 TDnet 줄은 업종이 비어 온다 — 사이트 캘린더의 그 회사 업종(한국어)으로 한 번 더(부동산·전력·가스, 10/30).
        r = self.row(f"{mkt}:{code}") if mkt == "jp" else None
        if r and r[5] in ("부동산", "전력", "가스", "전기·가스", "은행", "육운", "해운", "창고", "창고·운수"):
            return True
        return excluded(mkt, name or "", "", self.ind.get(f"{mkt}:{code}", "") or "", key=f"{mkt}:{code}")


H = History()


# ── 사건(새 실적) 보관 · 방송 ─────────────────────────────────────────────
pre_id = kv.pre_id


class Store:
    """보낸 알림의 기록 — 최근 5천 건. 요 며칠 것만 객체로 들고, 지난 것은 디스크(kv.py 의 ev 표)에 글로 둔다(12/29 — 24MB 를 늘 쥐고 있었다).
    파일(events.json)은 예전 모양 그대로다. **get() 이 돌려준 지난 알림은 사본이다** — 고쳤으면 update() 를 불러야 남는다."""

    KEEP, DAYS, COOL = 5000, 5, 6 * 3600                         # 들고 있을 기간(날). /api/live 는 나흘치를 준다. 만진 지 여섯 시간 안의 것은 안 내린다

    def __init__(self):
        self.path = DATA / "events.json"
        self.lock = threading.Lock()
        self.live, self.used, self.ids = {}, {}, {}              # 차례 -> 객체 · 차례 -> 마지막으로 만진 때 · 번호 -> 차례
        self.order = []                                          # 차례(오래된 것부터)
        if self.path.exists():
            r = subprocess.run([sys.executable, str(Path(__file__).with_name("pack.py")), "events", DB.path, str(self.path)],
                               capture_output=True, timeout=180)
            if r.returncode:
                log("알림 기록을 못 읽음 — 빈 것으로 시작", r.stderr.decode("utf-8", "replace")[-200:])
                keep_broken(self.path)
            else:
                cut = self._cut()
                for n, eid, det in pickle.loads(r.stdout):
                    self.order.append(n)
                    self.ids[eid] = n
                    if det >= cut:
                        self._thaw(n)
        self.next = self.order[-1] + 1 if self.order else 0
        self.subs = []                                          # SSE 손님들의 큐
        self.seen = set(self.ids)

    def __len__(self):
        return len(self.order)

    def reset(self, events=()):
        """기록을 통째로 바꾼다(시험용)."""
        with self.lock:
            DB.w("DELETE FROM ev")
            self.live, self.used, self.order = dict(enumerate(events)), {}, list(range(len(events)))
            self.next, self.ids = len(events), {e["id"]: i for i, e in enumerate(events)}
            self.seen = set(self.ids)

    def _cut(self):
        return (datetime.now(timezone.utc) - timedelta(days=self.DAYS)).isoformat()

    def _cold(self, n):
        return json.loads(DB.q("SELECT v FROM ev WHERE n=?", (n,))[0][0])

    def _thaw(self, n):
        self.live[n] = self._cold(n)
        DB.w("DELETE FROM ev WHERE n=?", (n,))

    def _freeze(self):
        """지난 알림을 디스크로. 잠금 안에서 불린다."""
        cut, idle, rows = self._cut(), time.time() - self.COOL, []
        for n, e in self.live.items():
            if (e.get("detected") or "") < cut and self.used.get(n, 0) < idle:
                rows.append((n, e["id"], e.get("key"), json.dumps(e, ensure_ascii=False).encode()))
        if rows:
            DB.many("INSERT OR REPLACE INTO ev(n, id, key, v) VALUES(?, ?, ?, ?)", rows)
            for r in rows:
                self.live.pop(r[0]), self.used.pop(r[0], None)

    def add(self, ev):
        with self.lock:
            if ev["id"] in self.seen:
                return False
            self.seen.add(ev["id"])
            n = self.next
            self.next += 1
            self.live[n], self.used[n], self.ids[ev["id"]] = ev, time.time(), n
            self.order.append(n)
            if len(self.order) > self.KEEP:                      # 하루 수백 건 — 켤 때 다시 훑어도 보낸 것을 또 보내지 않게 넉넉히
                old, self.order = self.order[:-self.KEEP], self.order[-self.KEEP:]
                gone = set(old)
                self.ids = {i: x for i, x in self.ids.items() if x not in gone}
                for x in old:
                    self.live.pop(x, None), self.used.pop(x, None)
                DB.w("DELETE FROM ev WHERE n<=?", (old[-1],))
            self._save()
        return True

    def get(self, eid):
        with self.lock:
            n = self.ids.get(eid)
            return None if n is None else self.live[n] if n in self.live else self._cold(n)

    def update(self, ev):
        with self.lock:
            n = self.ids.get(ev["id"])
            if n is not None:
                if n not in self.live:
                    DB.w("DELETE FROM ev WHERE n=?", (n,))
                self.live[n], self.used[n] = ev, time.time()
            self._save()

    def last(self, k=None):
        """최근 k 건을 새것부터 하나씩. self.lock 을 쥔 채로 부른다."""
        ns = self.order[-k:] if k else self.order
        for i in range(len(ns), 0, -200):
            part = ns[max(0, i - 200):i]
            cold = {n: v for n, v in DB.q("SELECT n, v FROM ev WHERE n BETWEEN ? AND ?", (part[0], part[-1]))}
            for n in reversed(part):
                if n in self.live:
                    yield self.live[n]
                elif n in cold:
                    yield json.loads(cold[n])

    def of(self, key, k=None):
        """그 회사 알림을 새것부터(최근 k 건 안에서). self.lock 을 쥔 채로 부른다."""
        lo = self.order[-k] if k and len(self.order) > k else -1
        ns = [n for n, e in self.live.items() if e.get("key") == key and n >= lo]
        cold = dict(DB.q("SELECT n, v FROM ev WHERE key=? AND n>=?", (key, lo)))
        for n in sorted(set(ns) | set(cold), reverse=True):
            yield self.live[n] if n in self.live else json.loads(cold[n])

    def _save(self):
        """모아서 20초에 한 번 쓴다 — 한 건마다 5천 건(약 10MB)을 통째로 다시 써서, 몰리는 시간엔 수백 번 10MB 글을 만들고
        버렸다(메모리 부풀기·파일 캐시, 11/30). 꺼질 때는 on_term 이 flush() 로 바로 쓴다. 잠금(self.lock) 안에서 불린다."""
        self._dirty = True
        if getattr(self, "_timer", None) is None:
            self._timer = threading.Timer(20, self.flush)
            self._timer.daemon = True
            self._timer.start()

    def _chunks(self):
        sep = b"["
        for i in range(0, len(self.order), 200):
            part = self.order[i:i + 200]
            cold = dict(DB.q("SELECT n, v FROM ev WHERE n BETWEEN ? AND ?", (part[0], part[-1])))
            for n in part:
                yield sep + (json.dumps(self.live[n], ensure_ascii=False).encode() if n in self.live else cold[n])
                sep = b", "
        yield b"[]" if sep == b"[" else b"]"

    def flush(self):
        with self.lock:
            self._timer = None
            if not getattr(self, "_dirty", False):
                return
            self._dirty = False
            self._freeze()
            put_file(self.path, self._chunks())

    def broadcast(self, ev):
        msg = "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        for q in list(self.subs):
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass
        ev["t_site"] = now_iso()


S = Store()


# ── 일본 가이던스 변천 ───────────────────────────────────────────────────
STAGES = ("최초", "1Q", "2Q", "3Q")


def stage_of(fy_end, published):
    """결산기 끝(YYYY-MM-DD)과 공시일 사이 달 수로 어느 결산단신의 예상인지 가른다."""
    m = (int(fy_end[:4]) * 12 + int(fy_end[5:7])) - (int(published[:4]) * 12 + int(published[5:7]))
    return "최초" if m >= 10 else "1Q" if m >= 7 else "2Q" if m >= 4 else "3Q" if m >= 0 else None


def keep_broken(path):
    """못 읽은 장부 — 빈 것으로 시작하면 다음에 쓸 때 덮어쓴다. 고칠 수 있게 사본을 남긴다."""
    try:
        shutil.copyfile(path, path.with_name(path.name + ".broken"))
    except OSError:
        pass


def load_map(path):
    """{열쇠: 값} JSON 장부 -> 디스크 묶음(kv.PackedRW). 푸는 것은 자식 프로세스가. 없거나 깨졌으면 빈 장부."""
    m = kv.PackedRW(kv.Raw(DB, path.name))
    if path.exists():
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("pack.py")), "map", DB.path, str(path), path.name],
                           capture_output=True, timeout=180)
        if r.returncode:
            log("장부를 못 읽음 — 빈 장부로 시작", path.name, r.stderr.decode("utf-8", "replace")[-200:])
            keep_broken(path)
    return m


def fc_same(a, b):
    """[매출, 영업이익, 순이익] 두 예상이 같은가 — 한쪽이 빈 칸은 안 견준다."""
    return a and b and all(x is None or y is None or abs(x - y) <= max(1, abs(y) * 1e-4) for x, y in zip(a, b))


class Guide:
    """회계연도마다 {최초·1Q·2Q·3Q: [매출, 영업이익]}.

    옛 이력은 저장소의 data/guidance_hist_jp.json(InvestingWiki 결산단신 이력에서 뜬 스냅샷),
    그 뒤로는 서버가 결산단신을 볼 때마다 /data/guide_jp.json 에 쌓는다. 실제(연간 실적)는
    사이트의 연간 표(D.ann.y)에서 붙인다."""

    def __init__(self, name="guide_jp.json", seed="guidance_hist_jp.json"):
        self.path, self.seed = DATA / name, seed
        self.lock = threading.Lock()
        self.own = load_map(self.path)
        self._seed = kv.Packed(kv.Raw(DB, seed)) if seed else {}

    def add(self, code, fc, published):
        if not fc or not fc.get("end") or all(fc.get(k) is None for k in ("rev", "opi", "ni")):
            return None
        st = stage_of(fc["end"], published)
        if not st:
            return None
        fy = fc["end"][:7]
        with self.lock:
            before = self.get(code).get(fy, {})
            prev = next((before[s] for s in reversed(STAGES[:STAGES.index(st)]) if s in before), None)
            now = [fc.get("rev"), fc.get("opi"), fc.get("ni")]
            self._put(code, fy, st, now)
        return {"stage": st, "prev": prev, "now": now, "end": fc["end"]}

    def _put(self, code, fy, st, vals):
        cur = self.own.get(code) or {}                    # 꺼내 고쳐 다시 넣는다 — 조각(PackedRW)은 꺼낸 것이 사본이다
        cur.setdefault(fy, {})[st] = vals
        self.own[code] = cur
        put_later(self.path, self.lock, lambda: kv.chunks(self.own))

    def add_rev(self, code, fc, published):
        """업적예상 수정 공시 — 결산단신 사이에 바뀐 연간 예상(연결만). {코드: {결산기: [[공시일, [매출, 영업이익, 순이익]], …]}}.
        같은 날 결산단신과 함께 낸 수정은 그 결산단신 단계 값과 같으면 적지 않는다(같은 숫자 두 번)."""
        if not fc or not fc.get("end") or all(fc.get(k) is None for k in ("rev", "opi", "ni")):
            return None
        fy = fc["end"][:7]
        now = [fc.get("rev"), fc.get("opi"), fc.get("ni")]
        with self.lock:
            if not hasattr(self, "rev"):
                self.rev = load_map(DATA / "guide_rev_jp.json")
            known = list(self.get(code).get(fy, {}).values()) + [v for _, v in self.rev.get(code, {}).get(fy, [])]
            cur = self.rev.get(code) or {}
            lst = cur.setdefault(fy, [])
            i = next((i for i, (d, _) in enumerate(lst) if d == published), None)
            if i is not None and fc_same(now, lst[i][1]):         # 적어 둔 공시를 다시 읽었다(서버가 다시 켜짐·되훑기) — 처음과 같은 답을 준다
                if any(a is None and b is not None for a, b in zip(lst[i][1], now)):      # AI 가 읽어 비었던 칸(거의 순이익)은 원문 값으로 채운다
                    lst[i][1] = [b if a is None else a for a, b in zip(lst[i][1], now)]
                    self.rev[code] = cur
                    put_later(DATA / "guide_rev_jp.json", self.lock, lambda: kv.chunks(self.rev))
                return {"stage": "수정", "prev": lst[i - 1][1] if i else self.last(code, fy), "now": lst[i][1], "end": fc["end"]}
            if i is not None or any(fc_same(now, k) for k in known[-2:]):
                return None
            prev = (lst[-1][1] if lst else None) or self.last(code, fy)
            lst.append([published, now])
            lst.sort()
            self.rev[code] = cur
            put_later(DATA / "guide_rev_jp.json", self.lock, lambda: kv.chunks(self.rev))
        return {"stage": "수정", "prev": prev, "now": now, "end": fc["end"]}

    def last(self, code, fy):
        return next((v for v in reversed(list(self.get(code).get(fy, {}).values())) if v), None)

    def knows(self, code, r):
        """수정 공시의 '직전 예상'이 우리가 아는 그 회사 예상인가. 개별 칸만 든 XBRL 은 이것이 맞을 때만 쓴다 — 연결 예상은 글에만 적고 XBRL 에는
        개별만 넣는 회사가 있다(중국전력·요코레이)."""
        fy, was = r["end"][:7], [r["prev"].get(k) for k in ("rev", "opi", "ni")]
        return any(v and sum(a is not None and b is not None for a, b in zip(was, v)) > 1 and fc_same(was, v)
                   for v in list(self.get(code).get(fy, {}).values()) + [v for _, v in self.revs(code).get(fy, [])])

    def revs(self, code):
        if not hasattr(self, "rev"):
            self.rev = load_map(DATA / "guide_rev_jp.json")
        return self.rev.get(code) or {}

    def put_us(self, code, published, g):
        """미국 — 보도자료 연간 전망 {fy_end, rev, op, eps} 를 그 단계에 적는다. [매출, 영업이익, EPS]."""
        st = stage_of(g["fy_end"] + "-28", published)
        if not st:
            return None
        with self.lock:
            before = self.get(code).get(g["fy_end"], {})
            prev = next((before[s] for s in reversed(STAGES[:STAGES.index(st)]) if s in before), None)
            now = [g.get("rev"), g.get("op"), g.get("eps")]
            self._put(code, g["fy_end"], st, now)
        return {"stage": st, "prev": prev, "now": now, "end": g["fy_end"]}

    def get(self, code, ann=None):
        seed = self._seed.get(code) or {}                   # 옛 이력 스냅샷(저장소 파일) — 이력을 받을 때 같이 묶음으로 적어 둔다(pack.py)
        out = {fy: dict(v) for fy, v in seed.items()}
        for fy, v in (self.own.get(code) or {}).items():
            if fy != "none":                            # 연간 전망을 안 내는 회사 표시
                out.setdefault(fy, {}).update(v)
        for y in (ann or {}).get("y") or []:
            if not y[5] and y[1]:                       # 확정 실적만
                out.setdefault(y[0][:7], {}).setdefault("실제", [y[1], y[2]])
        return out


GD = Guide()
GU = Guide("guide_us.json", None)                 # 미국 — 실적 보도자료의 연간 전망(AI 판독)


class GuideQ:
    """연간이 아닌 예상 — 다음 분기 누계·반기 누계(키옥시아·디스코는 연간 없이 이것만 낸다, 10/31).
    {코드: {예상 끝 YYYY-MM: {pub, fc:[매출,영업이익,순이익], months, base_end, base:[…], src}}}.
    같은 공시의 실적 누계(base)를 빼면 **다음 분기 단독 예상**이 된다."""

    def __init__(self):
        self.path = DATA / "guide_q.json"
        self.lock = threading.Lock()
        self.own = load_map(self.path)

    def add(self, code, rec, base, day, src="xbrl"):
        if not rec or not rec.get("end") or rec.get("rev") is None and rec.get("opi") is None:
            return None
        row = {"pub": day, "fc": [rec.get("rev"), rec.get("opi"), rec.get("ni")], "months": rec.get("months") or 0,
               "start": rec.get("start") or "", "src": src,
               "base_end": (base or {}).get("end", "")[:7] if base else "", "base": [base.get("rev"), base.get("opi"), base.get("ni")] if base else None}
        if rec.get("range"):
            row["range"] = rec["range"]
        with self.lock:
            cur = self.own.get(code) or {}
            cur[rec["end"][:7]] = row
            self.own[code] = cur
            put_later(self.path, self.lock, lambda: kv.chunks(self.own))
        return self.next_q(code, rec["end"][:7])

    def get(self, code):
        return dict(self.own.get(code) or {})

    def next_q(self, code, fc_end):
        """누계 예상 − 실적 누계 = 단독 예상. 3개월 차이면 분기, 6개월이면 하반기. -> {label, fyq, span, rev, opi, ni} 또는 None."""
        row = (self.own.get(code) or {}).get(fc_end)
        if not row:
            return None
        fc, base = row["fc"], row.get("base")
        diff = row["months"] - (_months_ym(row.get("start", "")[:7], row["base_end"]) if row.get("base_end") else 0)
        if row.get("src") == "ir":                               # 설명자료에서 읽은 것은 애초에 단독 값
            vals, span = fc, "분기"
        elif base and diff == 3:
            vals, span = [None if a is None or b is None else a - b for a, b in zip(fc, base)], "분기"
        elif base and diff == 6:
            vals, span = [None if a is None or b is None else a - b for a, b in zip(fc, base)], "하반기"
        elif not row.get("base_end") and row["months"] in (3, 6):
            vals, span = fc, "분기" if row["months"] == 3 else "상반기"
        else:
            return None
        return {"label": q_label_end(fc_end), "end": fc_end, "span": span, "pub": row["pub"],      # 1·4·7·10월에 끝나는 분기도 사이트와 같은 이름(12/24)
                "rev": vals[0], "opi": vals[1], "ni": vals[2]}


def _months_ym(a, b):
    try:
        return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1
    except (TypeError, ValueError):
        return 0


GQ = GuideQ()


def fmt_jpy(v):
    """엔 -> '2.50조 엔' / '1,234억 엔'."""
    if v is None:
        return "—"
    if abs(v) >= 1e12:
        return f"{v / 1e12:,.2f}조 엔"
    return f"{v / 1e8:,.0f}억 엔"


def fyq_label(code, end_ym):
    """달력 분기(4Q26)에 회사 회계연도 표기(FY3Q27)를 덧붙인다 — 사이트 가이던스 그림과 같은 규칙."""
    with H.lock:
        r = H.row(f"jp:{code}")
    m = re.match(r"(\d+)월", (r[3] if r else "") or "")
    if not m:
        return ""
    fm, y, mo = int(m.group(1)), int(end_ym[:4]), int(end_ym[5:7])
    fy_end_y = y if mo <= fm else y + 1
    q = ((mo - fm - 1) % 12) // 3 + 1
    return f"FY{q}Q{fy_end_y % 100:02d}"


# ── 텔레그램 ─────────────────────────────────────────────────────────────
STOPPING = [0.0]                                                 # 끄기 요청(SIGTERM)을 받은 때 — on_term 이 적고 40초 안에 끈다


class Telegram:
    """구독: 봇에게 아무 말이나(또는 /start) 보낸 대화방. /stop 이면 빠진다."""

    def __init__(self):
        self.path = DATA / "subscribers.json"
        try:
            self.subs = set(json.loads(self.path.read_text()))
        except (OSError, ValueError):
            self.subs = set()
        # 기존 봇이 보내던 대화방(TELEGRAM_CHAT_ID)은 /start 없이 바로 받는다.
        for cid in re.split(r"[,\s]+", os.environ.get("TELEGRAM_CHAT_ID", "")):
            if cid.lstrip("-").isdigit():
                self.subs.add(int(cid))
        self.offset = 0
        self._gates, self._gl = {}, threading.Lock()
        self._down = {}                                          # 대화방 -> 이때까지는 한 번만 해 본다(방금 여러 번 다 안 됐다)

    WAITS = (2, 5, 10, 20, 30)                                   # 끊김·서버 오류 때 다시 보내기까지(초)

    def api(self, method, data=None, files=None, timeout=60):
        """**한도에 걸리면 기다렸다 다시 보낸다**(11/04 회원님: 채널에만 몇 개 빠진다). 텔레그램은 채널·그룹에 1분 20건쯤만 받고
        넘으면 429(retry_after 초)를 준다 — 예전엔 그 실패를 적기만 하고 버렸다. 개인 대화방은 한도가 넉넉해 안 빠졌다.
        대화방마다 보내기를 줄 세우고(채널은 3초 간격), 429 면 retry_after 만큼 쉬고 다섯 번까지 다시.
        **보내다 끊기거나 텔레그램 쪽 오류(500·502·503)여도 다시 보낸다**(12/24 — 502 한 번에 그 회사 실적이 사라졌다). 다 보낸 뒤 답을
        못 받은 것(시간 초과 · 답을 기다리다 끊김 · 504)은 이미 올라갔을 수 있어 다시 안 보내고 TimeoutError 로 알린다(또 보내면 두 번 나간다).
        한 알림이 여러 번 다 안 되면 5분 동안은 그 방에 한 번씩만 해 보고 tg_again 에 넘긴다 — 텔레그램이 죽은 사이 일꾼 8개가 모두 여기 묶이면
        뒤에 온 공시는 사이트에 뜨는 것까지 10~30분 밀린다."""
        url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
        if files:
            body, ctype = multipart(data or {}, files)
        else:
            body, ctype = urllib.parse.urlencode(data or {}).encode(), "application/x-www-form-urlencoded"
        cid = (data or {}).get("chat_id")
        gate = self._gate(cid) if cid is not None and method.startswith("send") else None
        t0 = time.time()

        def give_up():                                           # 그만 되풀이하나
            now = time.time()
            if not gate or now < self._down.get(cid, 0):
                return True
            if attempt == 5 or now - t0 > 90:
                self._down[cid] = now + 300
                return True
            return False

        for attempt in range(6):
            if gate:
                with gate[0]:
                    w = gate[2] - (time.time() - gate[1][0])
                    if w > 0:
                        time.sleep(w)
                    gate[1][0] = time.time()
                if STOPPING[0] and time.time() - STOPPING[0] > 34:   # 곧 꺼진다 — 지금 보내면 갔는지 못 적고 꺼져 새 서버가 또 보낸다
                    raise RuntimeError("끄는 중 — 새 서버가 보낸다")
            req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype})
            got = False
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    got = True                                   # 200 이 왔다 — 뒤에 글이 끊겨도 보낸 것이다
                    self._down.pop(cid, None)
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                raw = e.read() or b"{}"
                try:
                    ra = int((json.loads(raw).get("parameters") or {}).get("retry_after") or 0)
                except ValueError:
                    ra = 0
                if e.code == 429 and attempt < 5:
                    log("텔레그램 한도 — 기다렸다 다시", cid, f"{ra or 5}초")
                    time.sleep((ra or 5) + 1)
                    continue
                if e.code == 504 and gate:
                    raise TimeoutError("HTTP 504") from e
                if e.code < 500 or give_up():
                    raise RuntimeError(f"HTTP {e.code} {raw[:200]!r}")
                why = f"HTTP {e.code}"
            except TimeoutError:
                raise
            except (OSError, http.client.HTTPException) as e:
                if got or not isinstance(e, urllib.error.URLError):   # URLError = 잇기·보내기 중(안 갔다) · 맨 오류 = 답을 기다리던 중(갔을 수 있다)
                    raise TimeoutError("답이 끊김") from e
                if give_up():
                    raise
                why = repr(e)[:100]
            log("텔레그램 전송 끊김 — 다시", cid, why)
            time.sleep(self.WAITS[attempt])
        raise RuntimeError("텔레그램 다시 보내기 다섯 번 실패")

    def _gate(self, cid):
        """대화방마다 [잠금, [마지막 보낸 때], 간격]. 채널·그룹(음수 id)은 3초, 개인은 0.5초."""
        with self._gl:
            g = self._gates.get(cid)
            if not g:
                g = self._gates[cid] = (threading.Lock(), [0.0], 3.0 if str(cid).startswith("-") else 0.5)
            return g

    def save(self):
        put_file(self.path, json.dumps(sorted(self.subs)))

    def targets(self):
        """보낼 곳: 채널·그룹(음수 id)이 있으면 그쪽에만(12/06 회원님: 개인 대화방과 채널에 2개씩 와서 채널만). 없으면 구독자 전부."""
        ch = [c for c in self.subs if str(c).startswith("-")]
        return ch or list(self.subs)

    def poll(self):
        """새 구독자를 받는다(롱폴링)."""
        while True:
            if not TG_TOKEN:
                time.sleep(60)
                continue
            try:
                r = self.api("getUpdates", {"offset": self.offset, "timeout": 50}, timeout=70)
                for u in r.get("result", []):
                    self.offset = u["update_id"] + 1
                    m = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
                    chat = m.get("chat") or {}
                    cid = chat.get("id")
                    if not cid:
                        continue
                    text = (m.get("text") or "").strip()
                    if text.startswith("/stop"):
                        self.subs.discard(cid)
                        self.save()
                        self.send_text(cid, "알림을 껐습니다. 다시 받으려면 /start")
                    elif cid not in self.subs:
                        self.subs.add(cid)
                        self.save()
                        self.send_text(cid, "어닝사무라이 실적 알림을 켰습니다 🔔\n미국·일본·홍콩 실적이 뜨면 바로 보내드립니다.\n끄려면 /stop")
            except Exception as e:                               # noqa: BLE001
                log("텔레그램 폴링:", e)
                time.sleep(5)

    def say(self, cid, text, reply=None):
        """글 한 건 -> 메시지 번호. 못 보내면 예외."""
        d = {"chat_id": cid, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}
        if reply:
            d.update(reply_to_message_id=reply, allow_sending_without_reply="true")
        return self.api("sendMessage", d).get("result", {}).get("message_id")

    def send_text(self, cid, text, reply=None):
        try:
            return self.say(cid, text, reply)
        except Exception as e:                                   # noqa: BLE001
            log("텔레그램 전송 실패", cid, e)

    def reply(self, ids, text, png=None):
        """앞서 보낸 앨범에 답장으로 덧붙인다 — '왜'·AI 판독은 몇십 초 늦게 오므로."""
        if not TG_TOKEN:
            return
        fid = None                                               # 첫 방에 올린 사진을 다음 방은 번호로 다시 쓴다(올리는 양 절반)
        for cid in self.targets():
            r = (ids or {}).get(cid)
            try:
                if png:
                    d = {"chat_id": cid, "caption": text[:1024], "parse_mode": "HTML"}
                    if r:
                        d.update(reply_to_message_id=r, allow_sending_without_reply="true")
                    try:
                        if not fid:
                            raise LookupError
                        self.api("sendPhoto", dict(d, photo=fid))
                    except Exception:                            # noqa: BLE001 — 처음 방이거나 번호가 안 먹으면 올린다
                        fid = tg_fid(self.api("sendPhoto", d, files={"photo": ("s.png", png, "image/png")}).get("result"))
                elif text:
                    self.send_text(cid, text, r)
            except Exception as e:                               # noqa: BLE001
                log("텔레그램 답장 실패", cid, e)

    def send_album(self, caption, pngs):
        """-> {대화방: 첫 메시지 번호} — 답장을 달 자리. **못 간 대화방은 안 들어 있다**(다 못 갔으면 {} — `lost`).
        번호가 None 인 대화방은 다 보냈는데 답만 못 받은 곳이다 — 간 것으로 친다."""
        ids = {}
        if not TG_TOKEN:
            return ids
        fids = None                                              # 첫 방에 올린 사진들의 번호 — 다음 방은 다시 올리지 않는다(12/02 텔레그램 업로드 하루 325MB)

        def one(cid, fids):
            """-> (첫 메시지 번호, 이번에 올린 사진 번호들 | None)"""
            media, files = [], {}
            for i, png in enumerate(pngs):
                if fids:
                    item = {"type": "photo", "media": fids[i]}
                else:
                    files[f"p{i}"] = (f"p{i}.png", png, "image/png")
                    item = {"type": "photo", "media": f"attach://p{i}"}
                if i == 0:
                    item.update(caption=caption, parse_mode="HTML")
                media.append(item)
            if len(pngs) == 1:
                d = {"chat_id": cid, "caption": caption, "parse_mode": "HTML"}
                r = (self.api("sendPhoto", dict(d, photo=fids[0])) if fids else
                     self.api("sendPhoto", d, files={"photo": files["p0"]})).get("result") or {}
                return r.get("message_id"), [tg_fid(r)]
            res = self.api("sendMediaGroup", {"chat_id": cid, "media": json.dumps(media)}, files=files).get("result") or [{}]
            return res[0].get("message_id"), [tg_fid(x) for x in res]

        for cid in self.targets():
            try:
                if not pngs:
                    ids[cid] = self.say(cid, caption)
                    continue
                try:
                    ids[cid], got = one(cid, fids)
                except TimeoutError:
                    raise
                except Exception:                                # noqa: BLE001 — 번호 재사용이 안 먹으면 예전처럼 올린다
                    if not fids:
                        raise
                    fids = None
                    ids[cid], got = one(cid, None)
                if not fids:
                    fids = got if len(got) == len(pngs) and all(got) else None
            except TimeoutError as e:
                log("텔레그램 답이 늦음 — 간 것으로 친다", cid, repr(e)[:80])
                ids[cid] = None
            except Exception as e:                               # noqa: BLE001
                log("텔레그램 앨범 실패", cid, e)
                if pngs and "HTTP 400" in str(e):                # 그림을 안 받는 것(크기·꼴) — 다시 보내도 같다. 글이라도 보낸다
                    try:
                        ids[cid] = self.say(cid, caption)
                    except TimeoutError:
                        ids[cid] = None
                    except Exception as e2:                      # noqa: BLE001
                        log("텔레그램 전송 실패", cid, e2)
        return ids

    def lost(self, ids):
        """보낼 곳이 있는데 한 곳에도 못 갔나(send_album 이 준 ids 로 본다)."""
        return bool(TG_TOKEN) and not ids and bool(self.targets())


def tg_fid(msg):
    """보낸 사진 메시지 -> 텔레그램 파일 번호(가장 큰 것). 없으면 None — 그때는 다음 방도 새로 올린다."""
    try:
        return (msg or {}).get("photo")[-1]["file_id"]
    except (TypeError, KeyError, IndexError):
        return None


def multipart(fields, files):
    b = "----es" + str(int(time.time() * 1000))
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for k, (fn, data, ct) in files.items():
        out.write(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fn}\"\r\n"
                  f"Content-Type: {ct}\r\n\r\n".encode())
        out.write(data)
        out.write(b"\r\n")
    out.write(f"--{b}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={b}"


TG = Telegram()
POOL = ThreadPoolExecutor(8)


# ── 사건 하나를 끝까지 ───────────────────────────────────────────────────
def fmt_money(v, cur):
    if v is None:
        return "N/A"
    sign = CUR_SIGN.get(cur, "")
    if cur in ("JPY",):
        return f"{sign}{v / 1e8:,.0f}억"
    return f"{sign}{v / 1e6:,.0f}M"


def yoy_of(points, label, rev):
    """같은 분기 전년 값과 견준다(라벨 'NQyy')."""
    m = re.match(r"(\d)([QH])(\d\d)", label or "")
    if not m or rev is None:
        return None
    prev = f"{m.group(1)}{m.group(2)}{int(m.group(3)) - 1:02d}"
    for p in points:
        if p[0] == prev and p[1]:
            return (rev / p[1] - 1) * 100
    return None


def fname(eid):
    return re.sub(r"[^A-Za-z0-9]+", "_", eid).strip("_")


# ── 텔레그램으로 보낼 것만 고른다(사이트에는 전부 뜬다) ─────────────────
# 회원님 규칙(10/29): 은행·증권·보험·화학·철강(·리츠)은 빼고, 시총 1조 원 이상은
# 무조건, 그 밑은 「잘 나왔을 때만」 — 매출 +15%↑ · 영업이익 +15%↑ 또는 흑자 전환 ·
# 분기 매출 역대 최고. 세 시장 같은 규칙. 숫자가 없는 작은 회사(홍콩 PDF 등)는 못 가린다.
# 회원님 규칙(10/30 갱신): 리츠·금융(은행·증권·보험·기타 금융)·화학·철강·신약 개발 바이오는 빼고,
# 시총 1,000억 원 밑도 뺀다. 그 밖은 **전부** 보낸다(앞서 두었던 '작은 회사는 잘 나왔을 때만'은 걷었다).
# 세 시장 같은 규칙. 사이트에는 여전히 전부 뜬다.
TG_OUT_JP = {"은행", "증권", "증권·선물", "보험", "기타금융", "기타 금융", "화학", "철강", "리츠", "부동산투자신탁",
             "銀行業", "証券、商品先物取引業", "保険業", "その他金融業", "化学", "鉄鋼", "REIT"}
TG_OUT_IND = re.compile(
    r"(?i)\bbanks?\b|savings institutions|insurance|insurers|investment bankers|brokers|capital markets|"
    r"finance|financial|credit services|asset management|investment managers|mortgage|"
    r"^chemicals$|chemicals|steel|real estate investment trusts|\breit\b")
# **신약 바이오만 뺀다 — 의료기기·진단·분석장비·대형 제약은 보낸다(회원님 11/24: "의료기기나 대형제약은 그래도 봐야지").**
# 예전에는 업종에 'biotechnology' 가 들면 통째로 뺐는데, 나스닥은 메드트로닉(Electromedical Apparatus)·애질런트(Laboratory Analytical
# Instruments)·애보트(Pharmaceutical Preparations)까지 'Biotechnology: …' 로 묶는다(미국 800곳) — 11/24 메드트로닉이 「업종 제외」로 안 나갔다.
# 지금은 약을 만드는 두 갈래(제약·바이오의약품)와 사업 설명이 신약 개발인 회사만, 그것도 시총 10조 원 밑일 때만 뺀다.
TG_BIO_IND = re.compile(r"(?i)^biotechnology$|biotechnology: (pharmaceutical preparations|biological products)|pharmaceuticals and biotechnology")
BIG_BIO_KRW = float(os.environ.get("TG_BIG_BIO_KRW", "1e13"))      # 10조 원 — 이 위는 '대형 제약'으로 보고 보낸다
# 캐는 회사(광산·석유가스 생산·정유·석탄) — 회원님 11/11: "미국에 쓰잘데없는 회사가 너무 많다. 텔레로 쏴주지 마." (markets.extractive 와 같은 규칙)
TG_OUT_EXTRACT = re.compile(
    r"(?i)oil & gas|oil/gas|oil and gas|oilfield|integrated oil|oil refining|natural gas|regulated gas|precious metals|metal mining|\bmining\b|"
    r"metals and minerals|metal fabrication|\bcoal\b|steel|aluminum|^gold$|^silver$|^copper$|uranium|\bpaper\b|pulp|forest products|lumber & wood|farming/seeds|farm products|agricultural inputs|agricultural chemicals|meat/poultry/fish")
TG_OUT_BUILD_US = re.compile(r"(?i)homebuilding|engineering & construction|line construction|bldg contractors|building materials|building products")   # 미국 EPC·건설·주택(11/13) — markets._BUILD_US
TG_OUT_BUILD_ADD = {"us:FLR", "us:KBR", "us:J", "us:ACM", "us:GVA", "us:STN", "us:TTEK", "us:ROAD", "us:ORN", "us:SHIM", "us:SLND", "us:CDNL", "us:WLDN", "us:MWH"}      # 업종으로 안 걸리는 EPC·토목(markets.BUILD_ADD)
TG_OUT_EXTRACT_JP = {"水産", "水産・農林業", "수산", "수산·농림", "パルプ・紙", "펄프·종이", "鉱業", "石油", "石油・石炭製品", "非鉄金属", "非鉄金属製品", "金属製品", "鉄鋼", "ガス", "광업", "석유", "석유·석탄제품", "비철금속", "비철금속제품", "금속제품", "철강", "가스"}
# 업종은 비철금속이지만 AI 수혜주(광케이블·반도체 소재)라 알림을 보내는 회사 — markets.EXTRACT_KEEP 과 같은 목록
TG_KEEP = {"jp:5802", "jp:5801", "jp:5803", "jp:5805", "jp:5016", "jp:5706",
     "jp:3436", "jp:3445", "jp:3433", "jp:5991",
     "us:PH", "us:HWM", "us:GNRC", "us:ATI", "us:CRS", "us:BKR", "us:XE",
     "us:PWR", "us:FIX", "us:EME", "us:IESC", "us:MTZ", "us:PRIM", "us:MYRG", "us:STRL"}
BIO_DESC = re.compile(r"創薬|新薬開発|バイオベンチャー|신약|바이오벤처|drug discovery|clinical[- ]stage|biopharmaceutical company",
                      re.I)
MIN_KRW = float(os.environ.get("TG_MIN_KRW", "1e11"))      # 1,000억 원
# 미국 1,000억~5,000억 원은 '좋은 회사'만 보낸다(회원님 12/10: "이런 병신 쓰레기 기업들이 왜 이렇게 많아 · 좋은 회사 빼고는 다 빼버려").
# 남기는 것: ① 성장 업종(반도체·AI·데이터센터·전력·방산·우주) ② 미용·뷰티 ③ 최근 4분기 매출이 평균 +15%↑ · 매 분기 +5%↑
# ④ 회원님이 직접 살린 회사(TG_SMALL_KEEP). 광산·석유는 업종 칸이 비어도 사업 설명으로 한 번 더 거른다.
MID_KRW = float(os.environ.get("TG_MID_KRW", "1e12"))      # 1조 원 — 5,000억~1조도 같은 기준(회원님 12/10)
TG_SMALL_KEEP = {"us:KRUS", "us:LWAY", "us:LSF", "us:TDUP", "us:RENT", "us:SERV", "us:ARBE", "us:LIDR", "us:SLNH",
                 "us:TP", "us:FATN", "us:CXDO", "us:NYXH", "us:HYPR", "us:CLPT", "us:STIM",
                 "us:SY", "us:NUS", "us:SKIN", "us:YSG", "us:SLSN",
                 "us:HNST", "us:VITL", "us:HDL", "us:FLNC", "us:ADSE", "us:SLDP", "us:ENVX",
                 "jp:8029"}   # 5,000억~1조에서 살린 곳(12/10)
SMALL_GROW = re.compile(r"(?i)semiconductor|\bchips?\b|data cent|artificial intelligence|\bAI\b|\bGPU|optical|photonic|"
                        r"power (equipment|generation|grid)|electrical (products|equipment)|aerospace|defen[cs]e|drone|space|satellite|"
                        r"energy storage|batter(y|ies)|\brestaurants?\b|"
                        r"반도체|데이터센터|인공지능|전력|방산|우주|드론|광통신|배터리|에너지 ?저장|레스토랑|외식|"
                        r"robot|로봇|클라우드|자율주행|생성형|半導体|データセンター|人工知能|生成AI|電力|防衛|宇宙|ドローン|光通信|蓄電|電池|ロボット")   # 식당 브랜드도 살린다(12/10)
SMALL_BEAUTY = re.compile(r"(?i)cosmetic|skin ?care|beauty|aesthetic|fragrance|hair care|화장품|미용|뷰티|에스테틱|성형|스킨케어")
SMALL_DIG = re.compile(r"(?i)\bmining\b|\bmine\b|copper|gold|silver|lithium|uranium|oil|natural gas|광산|구리|금광|석유|채굴")


# 일본·홍콩도 1,000억~1조 원은 거른다(회원님 12/10). 단 **소비재는 다 남긴다**("난 기본적으로 소비재들을 좋아하잖아").
# 업종이 소비재면 남기고, 업종이 상사·기계·전기기기로 잡혀도 하는 일이 소비재(의류·가전 매장·밥솥·악기 …)면 사업 설명으로 살린다.
# 지워지는 것은 주로 상사·기계·전기부품·건설·자동차부품 — 업황은 1조 원 넘는 대형주(화낙·덴소 …)로 본다. 사이트에는 그대로 뜬다.
CONS_SECTOR = {"식품", "식료품", "소매업", "섬유", "섬유제품", "서비스", "情報通信", "정보·통신", "통신", "정보통신", "의약품",
               "食料品", "小売業", "繊維製品", "サービス業", "情報・通信業", "医薬品",
               "경기소비재", "필수소비재"}          # 홍콩 업종(경기·필수소비재)
CONS_DESC = re.compile(r"의류|패션|여성복|남성복|아동복|스포츠웨어|속옷|신발|가전 양판|가전 매장|조리가전|생활가전|가전제품|소매|매장|점포|"
                       r"가발|낚시|골프|스포츠 용품|보석|장신구|주얼리|액세서리|자동차 판매|자동차용품|중고차|항공 운송|"
                       r"체인점|편의점|슈퍼|드러그|약국|식품|음료|주스|과즙|주류|외식|도시락|떡|즉석|잡화|완구|악기|피아노|문구|"
                       r"통신판매|온라인 판매|게임|애니|캐릭터|엔터|콘텐츠|여행|호텔|레저|교육|학원|생활용품|가구|인테리어|반려|"
                       r"食品|フーズ|ストア|スーパー|ドラッグ|薬局|"
                       r"(?i:apparel|retail|restaurant|consumer|beverage|food|toys?|gaming|hotel|travel|education)")


def asia_ok(ev, desc):
    """일본·홍콩 시총 1,000억~1조 원 — 소비재이거나 미국과 같은 '좋은 회사' 기준에 들면 보낸다."""
    if not ev.get("sector") and ev["mkt"] == "jp":
        return True              # 업종을 모르면(TDnet 줄) 지우지 않는다 — 잘못 지우는 것이 놓치는 것보다 나쁘다
    if (ev.get("sector") or "") in CONS_SECTOR or ev["key"] in TG_SMALL_KEEP or CONS_DESC.search(f"{ev.get('orig') or ''} {ev.get('name') or ''} {desc}"):
        return True
    return small_ok(ev, desc)


def small_ok(ev, desc):
    """미국 시총 1,000억~5,000억 원 회사 — 보낼 만한가(성장 업종 · 미용 · 매출 고성장 · 회원님이 살린 회사)."""
    k = ev["key"]
    if k in TG_SMALL_KEEP:
        return True
    txt = (H.ind.get(k, "") or "") + " " + desc
    if SMALL_BEAUTY.search(txt):
        return True
    if SMALL_DIG.search(txt):
        return False
    if SMALL_GROW.search(txt):
        return True
    with H.lock:
        f = (H.D.get("fin") or {}).get(k) or {}
    pts = {p[0]: p[1] for p in (f.get("points") or []) if len(p) > 1 and p[1]}
    labs = [p[0] for p in (f.get("points") or []) if len(p) > 1 and p[1]][-4:]
    ys = []
    for lab in labs:
        prev = pts.get(_prev_year(lab))
        if not prev:
            return False
        ys.append(pts[lab] / prev - 1)
    return len(ys) == 4 and sum(ys) / 4 > 0.15 and min(ys) > 0.05
# 코인 관련 회사 — 회원님 11/24: "미국·홍콩·일본 공통으로 비트코인이나 코인 관련 회사들도 다 빼버려." 채굴·거래소·코인 사 모으는 회사·
# 스테이블코인·웹3. 업종 칸에는 안 잡히는 회사가 많아(스트래티지 = 소프트웨어, 메타플래닛 = 업종 없음) 이름과 사업 설명으로 가른다.
# 가이던스를 올려도 안 보낸다. **'digital asset' 만으로는 안 건다** — 방송국(그레이 미디어)·콘텐츠 회사가 제 사이트를 그렇게 부른다.
# 'BTC' 도 안 건다(리버티 라틴아메리카의 통신 브랜드). 넓히기 전에 data/desc.json 전 종목에 돌려 새로 걸리는 것을 눈으로 볼 것.
CRYPTO = re.compile(
    r"(?i)bitcoin|ethereum|\bsolana\b|crypto|blockchain|stablecoin|\bweb3\b|\bdefi\b|"
    r"digital asset (treasury|mining|ecosystem|economy|infrastructure|technology)|mines digital assets|digital assets business|plus digital assets|"
    r"ビットコイン|暗号資産|仮想通貨|ブロックチェーン|イーサリアム|比特[幣币]|加密[貨货][幣币]|區塊鏈|区块链|虛擬資產|虚拟资产|"
    r"비트코인|이더리움|암호화폐|가상자산|스테이블코인|블록체인")
CRYPTO_KEEP = {"us:APLD"}      # 어플라이드디지털(AI 데이터센터) — desc.json 에 남의 설명(스테이블코인)이 잘못 붙어 있다


def is_rev(ev):
    """업적예상(가이던스) 수정 공시인가 — 실적 발표가 아니라서 이번 분기 숫자가 없다."""
    return (ev.get("preInfo") or {}).get("what") == "가이던스 수정"


def rev_move(r):
    """공시 한 줄 {n, prev, now} -> (1 올림 · -1 내림 · 0 그대로(0.5% 안), 글) 또는 None(직전 예상 없음). 적자가 끼면 % 대신 말로."""
    a, b = r.get("prev"), r.get("now")
    if a is None or b is None:
        return None
    way = 0 if abs(b - a) <= abs(a) * 0.005 else 1 if b > a else -1
    if a > 0 and b >= 0:
        return way, pct((b / a - 1) * 100)
    return way, "0%" if a == b else "흑자 전환" if b > 0 else "적자 전환" if a >= 0 else "적자 축소" if b > a else "적자 확대"


def rev_dir(ev):
    """수정 공시가 상향(1)인가 하향(-1)인가 — 영업이익 → 경상 → 세전 → 순이익 → 매출 가운데 **처음 움직인 것**이 간 쪽.
    아무것도 안 움직였으면 0. AI 가 읽은 숫자가 원문에 없으면(unsure) 어느 쪽으로도 치지 않는다."""
    if ev["preInfo"].get("unsure"):
        return 0
    way = {r["n"]: rev_move(r)[0] for r in ev["preInfo"]["rows"] if rev_move(r)}
    return next((way[n] for n in ("영업이익", "경상이익", "세전이익", "순이익", "매출") if way.get(n)), 0)


def guide_boom(ev):
    """가이던스를 크게 올렸나 — 관심 범위 밖(업종·시총)이어도 보낸다(회원님 10/30).
    이익(영업·경상·순) +30% 이상, 또는 매출 +15% 이상 올린 것. 직전 회사 예상 대비."""
    pairs = []
    g = None if is_rev(ev) else ev.get("guide")                  # 수정 공시는 원문에 적힌 직전 예상과만 견준다 — 우리 장부는 낡았을 수 있다(410A, 12/24)
    if g and g.get("prev"):
        names = ("매출", "영업이익", "EPS" if ev["mkt"] == "us" else "순이익")
        pairs += [(n, a, b) for n, a, b in zip(names, g["prev"], g["now"])]
    p = ev.get("preInfo")
    if is_rev(ev) and not p.get("unsure"):
        pairs += [(r["n"], r.get("prev"), r.get("now")) for r in p["rows"]]
    best = None
    for n, a, b in pairs:
        if a and b is not None and a > 0:
            c = (b / a - 1) * 100
            if (n == "매출" and c >= 15) or (n != "매출" and c >= 30):
                if not best or c > best[1]:
                    best = (n, c)
    return f"🚀 가이던스 급상향 ({best[0]} {pct(best[1])})" if best else ""


def tg_pick(ev, pts):
    """(보낼까, 왜)."""
    if blocked(ev["mkt"], ev.get("code") or ev["key"].split(":", 1)[-1]):
        return False, "회원님 제외 목록"                            # data/blocked.json — 가이던스 급상향이어도 안 보낸다
    with H.lock:
        site_out = ev["key"] in set(H.D.get("out") or [])
    if site_out and ev["mkt"] == "hk":
        return False, "사이트에서 뺀 회사(홍콩 정체·적자 등)"          # build.py 가 뺀 회사 — 사이트와 알림을 맞춘다(12/3)
    # 예상 수정 공시도 같다 — TDnet 줄에는 업종이 없어 은행지주(피데아)·해운(닛폰유센)·부동산(에스콘)과 시총 500억 원 미만(12/11
    # "500억 언더는 그냥 가져오지마")이 급상향으로 지나갔다(12/24 실제 공시 210건으로 확인).
    if site_out and is_rev(ev):
        return False, "사이트에서 뺀 회사(은행·부동산·운송·시총 500억 원 미만)"
    if hk_too_small(ev["key"], ev.get("cap") or 0, float(H.D.get("usdKrw") or 1400)):
        return False, "홍콩 시총 1,000억 원 미만"                  # 12/3 — 가이던스 급상향이어도 안 보낸다(사이트에서도 뺐다)
    if ev["mkt"] == "jp" and re.search(r"銀行|銀$|投資法人|ＥＴＦ|ＥＴＮ|国債|社債|債券|リート|^Ｏｎｅ|^上場|^ｉ[ＳＦ]|^ＧＸ|^ＮＦ|^ＭＸ|ブル$|ベア$",
                                       (ev.get("orig") or "").strip()):
        return False, "ETF·채권·은행 제외"                     # 회원님 11/03 — 회사가 아니다
    if ev["key"] not in TG_KEEP and (ev["key"] in TG_OUT_BUILD_ADD or TG_OUT_EXTRACT.search(H.ind.get(ev["key"], "") or "") or
                                     (ev["mkt"] == "us" and TG_OUT_BUILD_US.search(H.ind.get(ev["key"], "") or "")) or
                                     (ev["mkt"] == "jp" and (ev.get("sector") or "") in TG_OUT_EXTRACT_JP)):
        return False, "채굴·정유·건설 제외"                          # 가이던스 급상향이어도 안 보낸다
    with H.lock:
        desc = (H.D.get("descKo") or {}).get(ev["key"], "") + " " + (H.D.get("desc") or {}).get(ev["key"], "")
    if ev["key"] not in CRYPTO_KEEP and CRYPTO.search(unicodedata.normalize("NFKC", f"{ev.get('orig') or ''} {ev.get('name') or ''} {desc}")):
        return False, "코인 관련 제외"                              # 가이던스 급상향이어도 안 보낸다
    boom = guide_boom(ev)
    if not boom and (ev.get("guide") or {}).get("prev0"):        # 수정 공시로 이미 알린 급상향 — 글은 「유지」여도 결산 알림은 예전처럼 간다
        boom = guide_boom(dict(ev, guide=dict(ev["guide"], prev=ev["guide"]["prev0"])))
    if boom:
        return True, boom
    if ev["key"] not in TG_KEEP and ((ev["mkt"] == "jp" and (ev.get("sector") or "") in TG_OUT_JP) or
                                     TG_OUT_IND.search(H.ind.get(ev["key"], "") or "")):
        return False, "업종 제외"                                  # 살린 회사(ATI·카펜터)는 여기서도 안 거른다 — 'steel' 에 다시 걸려 빠졌다(12/24)
    # 일본 TDnet 줄은 업종이 비어 오는 일이 많다 — 이름으로 한 번 더(은행·증권·보험·금융·화학·철강).
    if ev["mkt"] == "jp" and not ev.get("sector") and re.search(
            r"銀行|証券|保険|ファイナンス|クレジット|リース|信託|化学|化成|鉄鋼|製鉄|製鋼|ＲＥＩＴ|投資法人", ev.get("orig", "")):
        return False, "업종 제외(이름)"
    if re.search(r"(?i)\bREIT\b|投資法人|리츠", ev.get("orig", "") + " " + ev.get("name", "")):
        return False, "리츠 제외"
    krw = (ev.get("cap") or 0) * 1e9 * float(H.D.get("usdKrw") or 1400)
    # 일본 신약 벤처는 세부 업종도 '신약'이라는 설명도 없는 곳이 있다(하트시드 219A · 이노바셀 504A) — 업종이 의약품인데 새 예상도 적자면 그것이다.
    jp_bio = is_rev(ev) and ev.get("sector") == "의약품" and any((r["now"] or 0) < 0 for r in ev["preInfo"]["rows"])
    if krw < BIG_BIO_KRW and (jp_bio or TG_BIO_IND.search(H.ind.get(ev["key"], "") or "") or BIO_DESC.search(desc)):
        return False, "신약 개발 바이오 제외"                          # 시총 10조 원 이상(대형 제약)은 보낸다
    if krw < MIN_KRW:
        return False, "시총 1,000억 원 미만" if krw else "시총 모름"
    if ev["mkt"] == "us" and krw < MID_KRW and not small_ok(ev, desc):
        return False, "미국 시총 1조 원 미만(성장·미용·식당·고성장 아님)"
    if ev["mkt"] in ("jp", "hk") and krw < MID_KRW and not asia_ok(ev, desc):
        return False, "시총 1조 원 미만(소비재·성장·고성장 아님)"
    return True, cap_won(ev)


def _prev_year(label):
    m = re.match(r"(\d)([QH])(\d\d)", label or "")
    return f"{m.group(1)}{m.group(2)}{int(m.group(3)) - 1:02d}" if m else ""


def live_hist(mkt, code):
    """사이트에 분기·반기 이력이 없는 회사(신규 상장 홍콩주 등) — 그 자리에서 stockanalysis 를 받는다.
    회원님(10/30): "원문을 못 읽으면 실적 사이트에서라도 긁어와서 이번 발표를 붙여라." """
    url = fi.url_for(mkt, code)
    if not url:
        return None
    try:
        txt = fi.get(url, timeout=12)
        rows, cur = fi.parse(txt) if txt else ({}, "")
    except Exception as e:                                       # noqa: BLE001
        log("이력 즉석 받기 실패", mkt, code, e)
        return None
    ends = sorted(rows)
    if len(ends) < 2:
        return None
    gaps = sorted((date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(ends, ends[1:]))
    half = 150 <= gaps[len(gaps) // 2] <= 220

    def lab(e):
        if half:
            return f"{1 if int(e[5:7]) <= 6 else 2}H{e[2:4]}"
        return fi.label_of(e)
    return {"freq": "H" if half else "Q", "cur": cur, "src": "sa",
            "points": [[lab(e), rows[e][0], rows[e][1]] for e in ends if rows[e][0]]}


def _apply_point(ev, pts, point):
    if not point:
        return pts
    lab = point["label"]
    # **한 칸 건너뛴 이름은 바로 다음 칸으로**(11/19 BBWI) — 이력의 마지막이 2Q26 인데 새 분기가 4Q26 이면
    # 이름 붙이기가 밀린 것이다(그 사이 분기를 건너뛰고 발표하는 회사는 없다). 그러면 전년비가 엉뚱한 분기와 견줘진다.
    qs = [p[0] for p in pts if re.match(r"\dQ\d\d$", p[0] or "")]
    if qs and re.match(r"\dQ\d\d$", lab):
        nx = lambda l: f"{int(l[0]) % 4 + 1}Q{int(l[2:]) + (l[0] == '4'):02d}"   # noqa: E731
        if lab == nx(nx(qs[-1])):
            log("분기 이름 한 칸 건너뜀 — 바로잡음", ev.get("key"), lab, "->", nx(qs[-1]))
            lab = point["label"] = nx(qs[-1])
    # **이미 가진 분기와 숫자가 똑같은 '새 분기'는 싣지 않는다**(11/04 재팬아이웨어: 2Q26 의 매출·영업이익이 3Q26 으로 한 번 더 섰다 —
    # 지난 분기 자료를 다음 분기로 잘못 이름 붙인 것). 매출과 영업이익이 0.1% 안에서 같은 다른 분기가 있으면 같은 분기다.
    for p in pts:
        if p[0] != lab and p[1] and point.get("rev") and abs(p[1] - point["rev"]) <= abs(p[1]) * 0.001 and \
                (point.get("opi") is None or (len(p) > 2 and p[2] is not None and abs(p[2] - point["opi"]) <= abs(p[2]) * 0.001 + 1)):
            log("같은 숫자가 이미 다른 분기로 있음 — 새 분기로 안 실음", ev.get("key"), lab, "=", p[0])
            return pts
    pts = [p for p in pts if p[0] != lab] + [[lab, point["rev"], point.get("opi")]]
    ev["point"] = [lab, point["rev"], point.get("opi"), point.get("ni"), point.get("eps")]
    ev["yoy"] = yoy_of(pts, lab, point["rev"])
    m = re.match(r"(\d)([QH])(\d\d)", lab)
    pv = next((p for p in pts if m and p[0] == f"{m.group(1)}{m.group(2)}{int(m.group(3)) - 1:02d}"), None)
    o, po = point.get("opi"), pv[2] if pv and len(pv) > 2 else None
    if o is not None and po is not None:
        if po > 0:
            ev["opiYoy"] = (o / po - 1) * 100
        elif o > 0:
            ev["turn"] = "흑자 전환"
        else:
            ev["turn"] = "적자 지속"
    return pts


def cal_gap(ev):
    """이 사건 날짜 − 캘린더에서 가장 가까운 그 회사 발표 예정일(일). 줄이 없으면 None."""
    with H.lock:
        r = H.row(ev["key"], ev["date"])
    try:
        return (date.fromisoformat(ev["date"]) - date.fromisoformat(r[0])).days if r else None
    except (ValueError, TypeError):
        return None


def not_release(ev, pts, had_labels):
    """**실적 발표가 아닌 것을 사이트에 '발표 완료'로 올리지 않는다(회원님 12/17: "앱러빈 오늘 실적발표 아니잖아").**
    12/16 앱러빈은 6주 지난 3분기 실적을 다시 쓴 야후 기사(「AppLovin (APP) Posts Strong Q3 2026 Results…」)로,
    스틸다이내믹스는 분기 중간 가이던스 보도자료(「Provides Fourth Quarter 2026 Earnings Guidance」)로 잡혀 12/17 칸에 ✓ 로 섰다.
    둘 다 AI 가 읽은 숫자는 이미 발표된 3Q26 이었다 — 예전엔 텔레그램만 막고 사이트에는 그대로 실었다.
    지금은 ① 읽은 분기(없으면 이번 분기 이름)가 이 사건 전에 이미 사이트에 있고 캘린더 예정일과 이틀 넘게 떨어졌으면(또는 줄이 없으면) 버린다
    ② 미국은 캘린더 예정일 ±4일 밖인데 새 분기 숫자를 못 읽었으면 버린다(가이던스·인수 발표·지난 실적 기사). 사유를 돌려준다."""
    gap = cal_gap(ev)
    lab = (ev.get("point") or [None])[0] or ev.get("tlab") or _target_label(ev, pts)
    if lab and lab in had_labels and (gap is None or gap >= 2 or gap < -4):
        return f"이미 발표된 분기({lab})"
    if ev["mkt"] == "us" and not ev.get("point") and (gap is None or abs(gap) > 4):
        return "캘린더 예정일 밖 · 새 분기 숫자 없음"
    return None


def _target_label(ev, pts):
    """이번 공시가 낸 분기 이름 — 미국은 캘린더 결산기, 그 밖은 이력의 마지막 분기 다음."""
    if ev["mkt"] == "us":
        try:
            return label_of(us_period(ev["key"], ev["date"]))
        except Exception:                                        # noqa: BLE001
            pass
    labs = [p[0] for p in pts if re.match(r"\d[QH]\d\d$", str(p[0]))]
    if not labs:
        return None
    last = max(labs, key=lambda l: (int(l[2:]), int(l[0])))
    n, k, y = int(last[0]), last[1], int(last[2:])
    top = 4 if k == "Q" else 2
    return f"{1 if n == top else n + 1}{k}{y + 1 if n == top else y:02d}"


_UNIT = [(r"십억|billion|bn\b", 1e9), (r"억", 1e8), (r"백만|million|mn\b|mm\b", 1e6), (r"천|thousand", 1e3)]


def _lab_prev(lab):
    """바로 앞 기간 이름 — 3Q26 -> 2Q26, 1Q26 -> 4Q25, 1H26 -> 2H25."""
    n, k, y = int(lab[0]), lab[1], int(lab[2:])
    top = 4 if k == "Q" else 2
    return f"{n - 1}{k}{y:02d}" if n > 1 else f"{top}{k}{y - 1:02d}"


def _ai_span(kind, period):
    """AI 가 읽은 숫자가 이력의 몇 칸치인가 — 분기 회사: 3개월 1 · 반기 2 · 9개월 3 · 연간 4 / 반기 회사: 반기 1 · 연간 2. 모르면 None."""
    per = period or ""
    nine = re.search(r"9개월|nine", per, re.I)
    half = re.search(r"상반기|하반기|반기|중간|6개월|six|half|interim", per, re.I)
    year = re.search(r"연간|통기|12개월|year", per, re.I) and not half
    if kind == "H":
        return None if nine else 1 if half else 2 if year else None       # 반기 이력 회사가 분기만 따로 낸 공시는 얹을 칸이 없다
    if nine:
        return 3
    if half:
        return 2
    if year:
        return 4
    return None if re.search(r"누계", per) else 1                           # 몇 달치인지 모르는 누계는 안 쓴다


def _point_from_ai(ev, pts, b):
    """AI 가 읽은 손익 표(fin)에서 이번 기간 — 전년 같은 기간 매출이 우리 이력과 2% 안일 때만 쓴다(단위·열을 그걸로 검산).

    **3개월 값만 받다가 홍콩이 통째로 밀렸다(11/24).** 반기 회사의 중간결산(6개월)은 그 회사 이력의 한 칸(1H·2H)인데 '3개월 값이
    아니다'라고 버려, 왕왕·네임슨·비타소이가 사이트 이력에 그 반기가 생길 때까지 40분~몇 시간 보류됐다(11월 홍콩 발송 38건의
    중앙값 175분). 지금은 숫자가 이력 몇 칸치인지 보고(`_ai_span`) 누계·연간이면 앞 칸들을 빼서 이번 칸을 만든다 — 회사가 낸 값과
    우리가 가진 값의 뺄셈이고, 전년 같은 기간(같은 칸 수의 합)이 2% 안에서 맞을 때만이다. 못 쓰면 왜인지 적는다."""
    def no(why):
        log("AI 숫자 못 씀", ev.get("key"), why)
        return None
    f = (b or {}).get("fin") if b else None
    if not f or not f.get("rev") or f["rev"][0] is None or f["rev"][1] is None:
        return no("손익 숫자 없음" if b else "AI 답 없음")
    lab = _target_label(ev, pts)
    if not lab:
        return no("이력에 기간 이름 없음")
    n = _ai_span(lab[1], f.get("period"))
    if not n:
        return no(f"기간이 이력과 안 맞음({f.get('period')} · 이력 {lab})")
    by = {p[0]: p for p in pts}
    cur_l = [lab]
    for _ in range(n - 1):
        cur_l.append(_lab_prev(cur_l[-1]))
    prev_l = [f"{l[:2]}{int(l[2:]) - 1:02d}" for l in cur_l]
    need = cur_l[1:] + prev_l
    if any(not (by.get(l) and by[l][1]) for l in need):
        return no(f"이력에 없는 기간 {[l for l in need if not (by.get(l) and by[l][1])]}")
    prev_rev = sum(by[l][1] for l in prev_l)
    before = sum(by[l][1] for l in cur_l[1:])

    def opi_of(ls):
        v = [by[l][2] if len(by[l]) > 2 else None for l in ls]
        return None if any(x is None for x in v) else sum(v)
    scales = [sc for pat, sc in _UNIT if re.search(pat, f.get("unit") or "", re.I)] or [1, 1e3, 1e6, 1e9]
    for sc in scales:
        if abs(f["rev"][1] * sc - prev_rev) <= abs(prev_rev) * 0.02:
            rev = f["rev"][0] * sc - before
            if rev <= 0:
                return no(f"뺀 값이 0 이하({lab})")
            op, po, bo = f.get("op"), opi_of(prev_l), opi_of(cur_l[1:])
            opi = None
            if op and op[0] is not None and bo is not None and (
                    n == 1 and (po is None or op[1] is None) or
                    po is not None and op[1] is not None and abs(op[1] * sc - po) <= abs(po) * 0.05 + 1):
                opi = op[0] * sc - bo
            ni = f.get("ni")
            return {"label": lab, "rev": rev, "opi": opi,
                    "ni": ni[0] * sc if n == 1 and ni and ni[0] is not None else None, "src": "ai"}
    return no(f"전년 값 안 맞음(AI {f['rev'][1]} {f.get('unit')} · 이력 {prev_rev:,.0f} · {n}칸)")


PEND_PATH = DATA / "pending_tg.json"
try:
    PEND = {pre_id(e): e for e in json.loads(PEND_PATH.read_text()).values()}
except (OSError, ValueError):
    PEND = {}
PEND_LOCK = threading.Lock()


def pend_add(ev):
    with PEND_LOCK:
        PEND[ev["id"]] = {k: v for k, v in ev.items() if not k.startswith("_") and not callable(v)}
        put_file(PEND_PATH, json.dumps(PEND, ensure_ascii=False, default=str))


def gh_live_watch():
    """**GitHub 수집기의 8-K 결과를 1분마다 받아 쓴다**(11/04 SM에너지 450분). 이 서버의 IP 는 SEC 가 자주 느리게 만들어(시간 초과가
    몇 시간씩) 8-K 를 늦게 보거나 숫자를 못 읽는다. GitHub 의 3분 루프(scrape_live_us)는 다른 IP 에서 같은 8-K 를 보고 손익 표까지
    읽어 data/live_us.json 에 적는다 — 거기 새 접수·숫자가 생기면 바로 사건을 만들거나 숫자 대기를 푼다. 중복은 한 회사·한 날 기록이 막는다."""
    seen = {}
    while True:
        try:
            d = json.loads(http_get(RAW + "live_us.json?t=" + str(int(time.time())), ua="es-rt", timeout=30))
            st = d.get("stocks", d)
            today = datetime.now(ET).date()
            for sym, v in st.items():
                if not isinstance(v, dict) or not v.get("acc") or not v.get("accepted"):
                    continue
                if abs((date.fromisoformat(v["accepted"][:10]) - today).days) > 1:
                    continue
                pr = v.get("pr") or {}
                sig = (v["acc"], pr.get("rev"))
                if seen.get(sym) == sig:
                    continue
                seen[sym] = sig
                key = "us:" + sym.replace("-", ".")
                point = None
                if pr.get("rev") and pr.get("end"):
                    point = {"label": label_of(us_period(key, v["accepted"][:10])), "rev": pr["rev"], "opi": pr.get("opi"),
                             "ni": pr.get("ni"), "eps": pr.get("eps")}
                # 숫자 대기 중인 같은 회사 사건이 있으면 그것을 푼다
                with PEND_LOCK:
                    pend = [(eid, ev) for eid, ev in PEND.items() if ev.get("key") == key]
                if pend and point:
                    for eid, ev in pend:
                        with PEND_LOCK:
                            PEND.pop(eid, None)
                            put_file(PEND_PATH, json.dumps(PEND, ensure_ascii=False, default=str))
                    log("GitHub 수집기 숫자로 대기 풀림", key, point["label"], point["rev"])
                    POOL.submit(safe, finish, dict(pend[0][1], _pend=True), point)
                    continue
                if H.skip("us", sym.replace("-", "."), sym):
                    continue
                url = v.get("url") or ""
                ev = base_event("us", sym.replace("-", "."), sym, v["accepted"][:16], ET, "SEC 실적 공시(8-K) · 수집 서버", url)
                if S.get(ev["id"]) or _tg_already(ev):
                    continue
                log("GitHub 수집기로 잡음", key, v["accepted"], "숫자 있음" if point else "숫자 없음")
                POOL.submit(safe, finish, ev, point)
        except Exception as e:                                   # noqa: BLE001
            log("GitHub 수집기 결과 받기 실패:", repr(e)[:120])
        time.sleep(60)


def pending_loop():
    """숫자 대기 공시 — 이력(사이트 payload 를 20분마다 다시 받는다)에 그 분기가 생기면 그 숫자로 보낸다. 사흘 지나면 접는다."""
    while True:
        time.sleep(300)
        try:
            with PEND_LOCK:
                items = list(PEND.items())
            for eid, ev in items:
                key = ev["key"]
                with H.lock:
                    fin = dict(H.D.get("fin", {}).get(key) or {})
                pts = [list(p) for p in fin.get("points") or []]
                lab = ev.get("tlab")
                hit = next((p for p in pts if p[0] == (lab or "") and p[1]), None) if lab else None
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(ev["published"])).total_seconds() / 3600
                if hit:
                    with PEND_LOCK:
                        PEND.pop(eid, None)
                        put_file(PEND_PATH, json.dumps(PEND, ensure_ascii=False, default=str))
                    log("숫자 생김 — 이제 보낸다", key, lab, hit[1])
                    POOL.submit(safe, finish, dict(ev, _pend=True), {"label": lab, "rev": hit[1], "opi": hit[2] if len(hit) > 2 else None})
                elif age > 24 * 10:                              # 열흘(회원님 11/03: "3Q 못 잡았으면 다시 잡아서 꼭 쏴줘") — 10-Q 는 보통 한 달 안
                    with PEND_LOCK:
                        PEND.pop(eid, None)
                        put_file(PEND_PATH, json.dumps(PEND, ensure_ascii=False, default=str))
                    log("숫자를 열흘 동안 못 구함 — 안 보냄", key)
        except Exception:                                        # noqa: BLE001
            log("숫자 대기 확인 실패", traceback.format_exc(limit=2))


# **한 회사 · 한 발표일 = 텔레그램 한 번.** 보도자료(와이어)로 먼저 보내고 8-K 가 뒤에 오면 PR_SENT 가 막았는데, 그 표는 메모리에만
# 있어 서버를 다시 올리면 사라졌다 — 켤 때 지난 공시를 다시 훑으면서 같은 실적을 「(90분 늦게 잡음)」으로 또 보냈다(11/03). 볼륨에 남긴다.
LATE_MAX_H = float(os.environ.get("LATE_MAX_H", "240"))  # 늦어도 찾은 건 보낸다(회원님 11/04: "늦더라도 무조건 다 보내되, 늦지 않게") — 열흘 넘은 것만 접는다
TGDAY_PATH = DATA / "tg_day.json"
try:
    TGDAY = set(json.loads(TGDAY_PATH.read_text(encoding="utf-8")))
except (OSError, ValueError):
    TGDAY = set()
TGDAY_LOCK = threading.Lock()
SENDING = set()                                  # 지금 보내는 중 — 볼륨에는 다 보낸 뒤에 적는다(보내다 꺼지면 켤 때 다시 보내게, 12/24)


def _tgday_save():
    """보낸 기록을 볼륨에 — 날짜가 오래된 것부터 버려 5천 건만. TGDAY_LOCK 을 쥐고 부른다."""
    keep = sorted(TGDAY, key=lambda x: x.rsplit("|", 1)[-1])
    TGDAY.difference_update(keep[:-5000])
    put_file(TGDAY_PATH, json.dumps([k for k in keep[-5000:] if k not in SENDING]))


TG_AGAIN = (300, 900, 2700, 7200)                # 텔레그램에 한 곳도 못 갔을 때 다시 해 볼 때까지(초)


def tg_again(ev, point, text, more):
    """어느 대화방에도 못 갔다 — '보냄' 기록을 지우고 5분·15분·45분·2시간 뒤 처음부터 다시(12/24: 못 가도 「보냄」으로 적혀 그날 실적이 사라졌다).
    그사이 서버가 다시 켜지면 tg_resume 이 잇는다."""
    with TGDAY_LOCK:
        SENDING.discard(_tgday_key(ev))
        TGDAY.discard(_tgday_key(ev))
        _tgday_save()
    n = ev["tgTry"] = (ev.get("tgTry") or 0) + 1
    ev["tg"] = ev["tgWhy"] = None
    S.update(ev)
    if n > len(TG_AGAIN):
        log("텔레그램에 끝내 못 보냄", ev["key"], ev.get("name"))
        return
    log("텔레그램에 한 곳도 못 감 — 다시", ev["key"], f"{TG_AGAIN[n - 1] // 60}분 뒤")
    t = threading.Timer(TG_AGAIN[n - 1], POOL.submit, (safe, finish, dict(ev, _pend=True, _text=text, _more=more), point))
    t.daemon = True
    t.start()


def _tgday_key(ev):
    """보낸 기록의 열쇠 — 결산 · 예상 상향(/pre) · 예상 하향(/pre-) · 실적 미리보기(/flash)를 따로 센다. 같은 날 나와도 서로 다른 소식이다
    (같은 날 상반기 하향과 연간 상향을 따로 내는 회사가 있다 — 한 열쇠면 먼저 나간 쪽이 뒤엣것을 막는다)."""
    return f"{ev['key']}{('/pre-' if rev_dir(ev) < 0 else '/pre') if is_rev(ev) else '/flash' if ev.get('preInfo') else ''}|{ev.get('date', '')}"


def _tg_already(ev):
    """같은 회사가 그날이나 전날(장후 보도자료 → 다음 날 아침 6-K) 이미 텔레그램으로 나갔나 — 볼륨 기록과 보관된 사건 둘 다 본다.
    **결산단신은 그보다 먼저 나간 적시공시(예상 수정·속보)에 막히지 않는다** — 결산이 본 알림이다. 거꾸로 적시공시는 그날 결산단신이
    나갔으면 안 보낸다(그 알림에 새 예상이 실린다). 예상 수정은 같은 날만 본다(12/24). 결산이 나간 **뒤에 다른 숫자로** 낸 수정은 새 소식이다."""
    try:
        d = date.fromisoformat(ev.get("date", ""))
    except ValueError:
        return False
    pre = bool(ev.get("preInfo"))
    days = {(d + timedelta(days=k)).isoformat() for k in ((0,) if is_rev(ev) else (-1, 0, 1))}
    if pre and _tgday_key(ev) in TGDAY:
        return True
    with S.lock:
        near = [e for e in S.of(ev["key"], 3000) if e.get("date") in days and e.get("t_tg")]
    if is_rev(ev) and ev.get("guide") and any(not e.get("preInfo") and (e.get("time") or "99") < ev["time"] for e in near):       # 같은 숫자면 guide 가 빈다
        return False
    return any(f"{ev['key']}|{x}" in TGDAY for x in days) or any(
        e.get("id") != ev.get("id") and (not e.get("preInfo") or pre and _tgday_key(e) == _tgday_key(ev)) for e in near)


def _tg_settled(old):
    """이미 보냈거나 안 보내기로 정한 사건인가. **보내기로 했는데(tg) 보낸 때(t_tg)가 없으면 보내다 꺼진 것** — 끝난 일로 치지 않는다(12/24)."""
    return bool(old and (old.get("t_tg") or (old.get("tgWhy") and not old.get("tg"))))


def tg_resume():
    """켤 때 한 번 — 다시 보내기를 기다리거나 보내던 중에 서버가 꺼진 알림을 마저 보낸다. 겹침은 finish 의 보낸 기록이 막는다."""
    cut = (datetime.now(timezone.utc) - timedelta(hours=LATE_MAX_H)).isoformat()      # 숫자를 며칠 기다리다 풀린 것도 있다
    with S.lock:
        left = [e for e in S.last(3000) if not e.get("t_tg") and e.get("detected", "") > cut
                and (e.get("tg") or (not e.get("tgWhy") and 0 < (e.get("tgTry") or 0) <= len(TG_AGAIN)))]
    for e in reversed(left):
        log("못 보낸 채 꺼진 알림 — 마저 보낸다", e["key"], e.get("name"))
        p = e.get("point")
        POOL.submit(safe, finish, dict(e, _pend=True), dict(zip(("label", "rev", "opi", "ni", "eps"), p)) if p else None)
    for e in [e for e in PEND.values() if is_rev(e)]:
        POOL.submit(safe, rev_unhold, e)


def finish(ev, point=None):
    """숫자가 있으면 차트를 그리고 · 보관 · 사이트 · 텔레그램."""
    key = ev["key"]
    if not ev.get("replay"):                     # 이미 보낼지 정한 공시 — 다시 그리지도 않는다(켤 때 다시 훑는 몫)
        if _tg_settled(S.get(ev["id"])):
            return
        if _tg_already(ev):                      # 같은 회사 같은 날 실적을 이미 텔레그램으로 보냈다(다른 경로·재시작 뒤)
            log("이미 보낸 실적 — 다시 안 보냄", _tgday_key(ev))
            return
    with H.lock:
        fin = dict(H.D.get("fin", {}).get(key) or {})
        seg = H.D.get("seg", {}).get(key)
    # 이 사건 **전에** 사이트가 이미 가진 분기 — 그 분기를 낸 지 며칠 된 회사를 '방금 발표'로 다시 보내지 않으려고(11/03 마이크로소프트)
    had_labels = {p[0] for p in (fin.get("points") or []) if len(p) > 1 and p[1]}
    if len(fin.get("points") or []) < 2 or fin.get("freq") not in ("Q", "H"):
        got = live_hist(ev["mkt"], ev["code"])
        if got:
            fin = got
            ev["finAll"] = got                                   # 사이트·그림이 이 이력으로 그린다
    pts = [list(p) for p in fin.get("points") or []]
    cur = ev.get("cur") or fin.get("cur") or {"us": "USD", "jp": "JPY", "hk": "HKD"}[ev["mkt"]]
    ev["cur"] = cur
    pts = _apply_point(ev, pts, point)
    text = ev.pop("_text", "")
    more = ev.pop("_more", None)
    box = {}
    names = seg_names_now(seg)
    # '왜'는 본문만 읽고 바로 — IR 첨부는 따로 읽어 사업부 숫자만 채운다(답장을 늦추지 않게).
    th = threading.Thread(target=lambda: box.update(b=brief.why(ev["name"], text, names=names)), daemon=True)
    th.start()
    # 🏢 비즈니스 한 줄은 앨범 글 맨 위에 꼭 — 미리 만든 게 없으면 지금 만든다(몇 초).
    if not biz_of(ev) and brief.enabled():
        with H.lock:
            d = (H.D.get("descKo") or {}).get(key) or (H.D.get("desc") or {}).get(key) or ""
        got = brief.biz_lines({key: f"{ev['name']} ({ev.get('orig', '')}) | {(d or text)[:800]}"}, timeout=40)
        if got.get(key):
            BIZ[key] = got[key]
            put_file(BIZ_PATH, json.dumps(BIZ, ensure_ascii=False))
        log("비즈니스 즉석", key, got.get(key) or "못 만듦")
    # 회원님(10/30): "못 채울 거면 바로 쏘지 말고 다 완성해서 쏴 — 그렇다고 못 채웠다고 안 쏘지는 말고."
    # 이번 분기 가이던스나 사업부가 비면 AI 원문 판독(최대 80초)을 기다려 채운 다음 앨범을 보낸다. 못 채우면 그대로 보낸다.
    seg_missing = bool(seg) and point is not None and not ev.get("segPoint")
    guide_missing = ev["mkt"] in ("jp", "us") and not ev.get("guide") and not ev.get("guideQ") and not ev.get("preInfo")
    b_early = None
    if (seg_missing or guide_missing) and brief.enabled():
        th.join(80)
        b_early = box.get("b")
        if b_early:
            g = b_early.get("fyg")
            if guide_missing and g:
                try:
                    gd = (GU.put_us(ev["code"], ev["kstDate"], g) if ev["mkt"] == "us" else
                          GD.add(ev["code"], {"end": g["fy_end"] + "-28", "rev": g.get("rev"), "opi": g.get("op")}, ev["date"]))
                    # AI 가 단위를 틀리면(백만 엔을 엔으로) 급상향으로 오인한다 — 직전 예상의 절반~두 배 밖이면 안 쓴다
                    pv, nw = (gd or {}).get("prev"), (gd or {}).get("now")
                    if gd and not (pv and pv[0] and nw and nw[0] and not 0.5 <= nw[0] / pv[0] <= 2):
                        ev["guide"] = gd
                except Exception:                                # noqa: BLE001
                    log("가이던스 채우기 실패", key, traceback.format_exc(limit=1))
            if seg_missing:
                sp0 = seg_ai_try(ev, b_early, seg)
                if sp0:
                    ev["segPoint"] = sp0
        log("완성 기다림", key, "가이던스", "채움" if ev.get("guide") else "없음", "· 사업부", "채움" if ev.get("segPoint") else "없음")
    # **이번 분기 숫자가 없으면 텔레그램을 보내지 않는다(회원님 11/02: "확실하게 3Q 숫자까지 다 채워진 상태에서만 보내").**
    # ① 보도자료 손익 표를 AI 가 읽은 값(전년 같은 분기가 우리 SEC 값과 2% 안일 때만) ② 그래도 없으면 사이트에는 싣고
    # 텔레그램은 미뤄 PENDING 에 넣는다 — pending_loop 가 5분마다 이력(SEC·TDnet·stockanalysis)에 그 분기가 생겼는지 보고 그때 보낸다.
    if point is None and not ev.get("replay") and not ev.get("_pend") and ev["mkt"] == "us":
        g0 = cal_gap(ev)
        if g0 is None or abs(g0) > 4:            # 예정일 밖인데 숫자도 없다 — 숫자 대기로 사이트에 올리지 않는다(12/17)
            log("실적 아님으로 봄 — 사이트에 안 올림", key, "캘린더 예정일 밖 · 숫자 없음", ev.get("title", "")[:80])
            return
    # **예상 수정 공시는 분기 숫자를 기다리지 않는다**(회원님 12/24: "가이던스 상향 공시도 바로 알림 오게 해줘" · 12/25: "하향도 바로 받기").
    # 상향도 하향도 바로 보낸다. 그대로이거나 숫자를 못 믿는 것만 보낼지를 예전 문턱(AI 가 읽은 표의 전년 값이 우리 이력과 맞나)으로 가른다. 그 셈으로 나온
    # '이번 분기'는 연간 예상에서 앞 분기를 뺀 값이라 **싣지 않는다** — 3360·7965·3776·338A 그림에 회사가 말한 적 없는 4Q26 막대가 섰다.
    rev = is_rev(ev)
    if rev and not rev_dir(ev) and not ev.get("replay") and not (ev.get("_pend") and (ev.get("tg") or ev.get("tgTry"))):       # 뒤엣것 = 이미 보내기로 하고 텔레그램만 못 닿은 것
        moved = any(m and m[0] for m in map(rev_move, ev["preInfo"]["rows"]))
        if moved:
            th.join(90)
        if not moved or not _point_from_ai(ev, pts, box.get("b")):
            try:
                ok0, why0 = tg_pick(ev, pts)
            except Exception:                                    # noqa: BLE001
                ok0, why0 = True, None
            ev["tg"], ev["tgWhy"] = False, why0 if not ok0 else "원문에서 숫자 확인 못 함" if ev["preInfo"].get("unsure") else "가이던스 그대로"
            ev.pop("hold", None)
            S.add(ev)
            S.broadcast(ev)
            S.update(ev)
            log("예상 수정 공시 · 안 보냄", key, ev["tgWhy"], guide_status(ev))
            return
    if point is None and not rev and not ev.get("replay") and ev["mkt"] in ("us", "jp", "hk"):
        lab0 = _target_label(ev, pts)
        have = next((p for p in pts if p[0] == lab0 and p[1]), None) if lab0 else None
        if have:                                  # 이력(SEC·TDnet)에 이미 그 분기가 있다
            point = {"label": lab0, "rev": have[1], "opi": have[2] if len(have) > 2 else None}
        else:
            th.join(90)
            point = _point_from_ai(ev, pts, box.get("b"))
        if point:
            pts = _apply_point(ev, pts, point)
            log("숫자: 보도자료 손익 표(AI, 전년 검산 통과)", key, point["label"], point["rev"])
        else:
            # 어차피 안 보낼 회사(소형주·은행·보험·제외 업종)는 숫자를 기다리지 않는다 — 사유를 바로 적는다(11/13: '사유 없는 미발송' 18건이
            # 전부 이런 회사였는데, 진짜로 기다리는 속보(나카니시)와 섞여 구별이 안 됐다). 숫자 대기에는 보낼 회사만 남긴다.
            try:
                ok0, why0 = tg_pick(ev, pts)
            except Exception:                                    # noqa: BLE001
                ok0, why0 = True, None
            if not ok0:
                ev["tg"] = False
                ev["tgWhy"] = why0
                ev["tlab"] = _target_label(ev, pts)
                if S.add(ev) or True:
                    S.broadcast(ev)
                    S.update(ev)
                log("숫자 없음 · 텔레그램 대상 아님", key, why0)
                return
            ev["hold"] = True
            ev["tgWhy"] = None
            ev["tlab"] = _target_label(ev, pts)
            if S.add(ev) or True:
                S.broadcast(ev)
                S.update(ev)
            pend_add(ev)
            log("숫자 대기 — 이번 분기 숫자를 구할 때까지 텔레그램 보류", key)
            return
    ev.pop("hold", None)
    if not ev.get("replay") and not ev.get("_pend"):
        nr = not_release(ev, pts, had_labels)
        if nr:
            log("실적 아님으로 봄 — 사이트에 안 올림", key, nr, ev.get("title", "")[:80])
            return
    with H.lock:
        ann = H.D.get("ann", {}).get(key)
        G = H.D.get("fcst", {}).get(key)
    gh = GD.get(ev["code"], ann) if ev["mkt"] == "jp" else GU.get(ev["code"], ann) if ev["mkt"] == "us" else None
    if gh and sum(1 for v in gh.values() for s in v if s != "실제") < 3:
        gh = None                                                # 한두 칸짜리 변천은 안 그린다
    if ev["mkt"] == "jp" and GQ.get(ev["code"]):
        gh = dict(gh or {}, _q=GQ.get(ev["code"]))               # 분기 가이던스 vs 실제 그림(연간을 안 내는 회사)
    if ev["mkt"] == "jp" and gh and GD.revs(ev["code"]):
        gh = dict(gh, _r=GD.revs(ev["code"]))                    # 결산단신 사이의 업적예상 수정
    # 보낼지부터 정한다 — 안 보낼 회사(소형주·제외 업종)도 그림을 다 그리고 볼륨에 쌓았다(12/24: 발표마다 크로미움·주가·SEC 요청이 헛돌았다).
    try:
        pick = (True, "시험") if ev.get("replay") else tg_pick(ev, pts)
    except Exception:                                            # noqa: BLE001
        log("보낼지 정하기 실패", key, traceback.format_exc(limit=2))
        pick = None
    draw = pick is None or pick[0]
    pngs = [] if not draw else None
    if draw and H.html:
        try:                                                     # 사이트 화면 그대로 찍는다
            ev_s = {k: v for k, v in ev.items() if not k.startswith("_")}
            try:
                ev_s["px"] = price_history(key)                 # 주가 2년 그림(회원님 11/03) — 한 시간 캐시
            except Exception:                                    # noqa: BLE001
                pass
            pngs = shot.render(ev_s, gh)
        except Exception:                                        # noqa: BLE001
            log("사이트 그림 실패", key, traceback.format_exc(limit=2))
    if draw and not pngs:
        log("사이트 그림 없음 — matplotlib 로", key, (shot.LAST_ERR[0] or "시간 초과").replace("\n", " ")[-200:])
        try:
            import charts                                          # 예비 그림 — 처음 쓸 때만 불러온다
            pngs = charts.render(ev, pts, seg, fin.get("freq", "Q"), ann, G, gh)
        except Exception:                                        # noqa: BLE001
            log("차트 실패", key, traceback.format_exc(limit=2))
            pngs = []
    for i, png in enumerate(pngs):
        try:                                                     # 디스크가 차도 알림은 간다(12/02 볼륨 5GB 가 가득 차 finish 가 여기서 죽었다)
            (DATA / "charts").mkdir(exist_ok=True)
            (DATA / "charts" / f"{fname(ev['id'])}_{i}.png").write_bytes(png)
        except OSError as e:
            log("그림 저장 실패", ev.get("id"), e)
    ev["charts"] = [f"/chart/{fname(ev['id'])}_{i}.png" for i in range(len(pngs))]
    if not ev.get("replay") and not S.add(ev):
        # 이미 본 공시 — 다만 **텔레그램을 보낼지 정하기 전에** 서버가 꺼졌던 것(재배포)이면 다시 한다.
        # 아오이전자(6832, 10/30)가 그렇게 빠졌다: 앞 서버가 받아 적고 그리는 사이 재배포로 꺼졌고,
        # 새 서버는 '본 것'이라 건너뛰었다.
        if _tg_settled(S.get(ev["id"])):
            return
    replay = ev.get("replay")
    send, why = pick or tg_pick(ev, pts)
    if not replay:                               # 시험은 사이트·보관을 안 건드리고 텔레그램으로만
        S.broadcast(ev)
        # **이미 발표된 분기는 다시 안 보낸다.** 큰 회사를 늘 뉴스로 보다 보니 며칠 지난 분석 기사(「Microsoft … Q1 Earnings」)가 새 발표처럼
        # 잡혀 지난주 실적이 텔레그램으로 또 나갔다(11/03). 그 분기 숫자가 이 사건 전에 이미 사이트에 있었고, 캘린더상 발표일이 이틀 넘게
        # 지났으면(또는 캘린더 줄이 없으면) 지난 발표다. 숫자 대기에서 풀린 것(_pend)은 이 사건이 처음 잡은 것이므로 예외.
        if send and not ev.get("_pend"):
            tl = ev.get("tlab") or _target_label(ev, pts)
            with H.lock:
                r0 = H.row(key, ev["date"])
            try:
                old_row = (not r0) or (date.fromisoformat(ev["date"]) - date.fromisoformat(r0[0])).days >= 2
            except ValueError:
                old_row = True
            if tl and tl in had_labels and old_row:
                send, why = False, f"이미 발표된 분기({tl})"
                log("이미 발표된 분기 — 안 보냄", key, tl)
    ev["tg"], ev["tgWhy"] = send, why
    ids = {}
    # **너무 늦은 알림은 텔레그램으로 안 보낸다**(11/04 BBB푸즈 「1875분 늦게 잡음」 — 하루 반 지난 실적이 속보처럼 나갔다).
    # 공개된 지 6시간이 넘었으면 사이트에만 싣는다. 텔레그램은 '방금 나온 실적'만.
    if send and not replay:
        try:
            late_h = (datetime.now(timezone.utc) - datetime.fromisoformat(ev["published"])).total_seconds() / 3600
        except (KeyError, ValueError):
            late_h = 0
        if late_h > LATE_MAX_H:
            send, why = False, f"너무 늦음({late_h:.0f}시간)"
            ev["tg"], ev["tgWhy"] = send, why
            log("너무 늦은 실적 — 텔레그램 안 보냄", key, f"{late_h:.1f}시간")
    if send and not replay:
        # **보내기 직전에 한 번 더, 잠금 안에서 확인하고 바로 적는다** — 숫자 대기 중이던 같은 회사 사건 셋이 한꺼번에 풀려
        # 톰슨로이터가 같은 순간 세 번 나갔다(11/03). 셋 다 '아직 안 보냄'을 본 뒤 보냈기 때문이다.
        with TGDAY_LOCK:
            if _tg_already(ev):
                old = S.get(ev["id"]) or {}
                if old is not ev and (old.get("tg") or old.get("tgTry")):
                    return                       # 같은 공시를 다른 갈래(켤 때의 tg_resume)가 보내는 중 — 그 기록을 덮으면 다시 보내기가 막힌다
                send, why = False, "이미 보냄"
                ev["tg"], ev["tgWhy"] = send, why
            else:
                TGDAY.add(_tgday_key(ev))
                SENDING.add(_tgday_key(ev))
    if send and ev["mkt"] == "jp" and not ev.get("preInfo"):
        guide_told(ev)                           # 숫자를 기다리는 사이 수정 공시가 먼저 나갔으면 그 값과 견준다 — 같은 상향을 또 말하지 않는다
    if send:                                     # ① 그림·핵심 숫자 먼저 — 몇 초 안에
        ids = TG.send_album(("🧪 <i>지난 공시 다시 보내기(시험)</i>\n" if replay else "") + caption(ev), pngs)
        if not replay and TG.lost(ids):
            tg_again(ev, point, text, more)
            return
        ev["t_tg"] = now_iso()
        if not replay:
            with TGDAY_LOCK:
                SENDING.discard(_tgday_key(ev))
                _tgday_save()
            late_note(ev, ids)
    if not replay:
        S.update(ev)
    log(f"실적 {ev['mkt']}:{ev['code']} {ev['name']} · 공개 {ev.get('published')} 감지 {ev['detected']} "
        f"텔레그램 {'보냄 ' + ev['t_tg'] if send else '안 보냄'} ({why}) · 그림 {len(pngs)}")
    th.join(100)                                 # ② '왜'는 받는 대로 답장으로
    b = box.get("b")
    if more:                                     # ③ IR 자료 — 본문에 사업부 표가 없었을 때만 따로 읽는다
        def ir():
            extra = more()
            if not extra.strip():
                return
            if ev["mkt"] == "jp" and not ev.get("guide") and not ev.get("guideQ"):
                nq = brief.next_q_from_text(ev["name"], extra)      # 결산단신엔 없고 설명자료에만 다음 분기 전망(르네사스형)
                if nq:
                    rec = {"start": "", "end": nq["end"] + "-28", "rev": nq.get("rev"), "opi": nq.get("op"), "ni": None, "months": 3, "kind": "Q1"}
                    q = GQ.add(ev["code"], rec, None, ev["date"], src="ir")
                    if q:
                        ev["guideQ"] = q
                        guide_q_compare(ev)
                        NOG.pop(ev["code"], None)
                        log("분기 가이던스(IR 자료)", key, q["label"], q.get("rev"))
                        if ids:
                            TG.reply(ids, guide_q_line(ev) + " <i>(IR 설명자료)</i>", None)
            b2 = brief.why(ev["name"], text + extra, names=names)
            if b2:
                ser_add_q(key, b2, ev.get("cur") or "USD")
            if b2 and b2.get("segs"):
                e2 = dict(ev, brief=dict(ev.get("brief") or b or {}, segs=b2["segs"], unit=b2.get("unit"),
                                         basis=b2.get("basis"), scale=b2.get("scale")))
                sp = seg_ai_try(e2, e2["brief"], seg)
                if sp and not ev.get("replay"):
                    ev["segPoint"] = sp
                    S.update(ev)
                    S.broadcast(ev)
                log("IR 자료 사업부", key, "받음" if sp else "못 씀")
        threading.Thread(target=ir, daemon=True).start()
    if not b:
        return
    ev["brief"] = b
    gpng = None
    if ev["mkt"] == "us" and b.get("fyg") and not b_early:   # 이번 보도자료의 연간 전망 — 앨범 전에 못 받았을 때만 답장에
        try:
            ev["guide"] = GU.put_us(ev["code"], ev["kstDate"], b["fyg"])
            gh2 = GU.get(ev["code"], ann)
            if H.html and sum(1 for v in gh2.values() for s in v if s != "실제") >= 3:
                gpng = (shot.render(dict({k: v for k, v in ev.items() if not k.startswith("_")}, onlySeg="guide"), gh2) or [None])[0]
        except Exception:                                        # noqa: BLE001
            log("미국 가이던스 실패", key, traceback.format_exc(limit=2))
    try:
        if not rev:                                              # 수정 공시의 표는 실적이 아니라 예상이다 — 사업부 이력에 넣지 않는다
            ser_add_q(key, b, ev.get("cur") or "USD")
    except Exception:                                            # noqa: BLE001 — 추이 표 하나 못 읽어도 답장('왜'·AI 판독)은 간다
        log("분기 추이 표 실패", key, traceback.format_exc(limit=1))
    had_seg = bool(ev.get("segPoint"))
    sp = None if had_seg or rev else seg_ai_try(ev, b, seg)
    if sp:
        ev["segPoint"] = sp                     # 사이트 부문 막대에 이번 분기를 곧바로 얹는다
    if not replay:
        S.update(ev)
        S.broadcast(ev)                          # 사이트 상세창에도 '방금 발표 사업부별'
    if send:
        text = followup(ev)
        segpng = None
        # 그림이 하나도 없던 회사(이력 없는 신규 상장 등)는 원문 손익 표의 이번/전년 비교를,
        # 사이트에 사업부별이 없는 회사는 원문 사업부 표를 그려 붙인다(둘 다 AI 판독, 표에 그렇게 적는다).
        alt = (SEGAI.get(key) or {}).get("alt") and SEGAI[key].get("label") == (ev.get("point") or [None])[0]
        want = "fin" if b.get("fin") and not pngs and not rev else ""     # 한 분기짜리 사업부 표는 안 보낸다(시계열이 아니면 의미 없다)
        if want and H.html:
            try:
                segpng = (shot.render(dict({k: v for k, v in ev.items() if not k.startswith("_")}, onlySeg=want)) or [None])[0]
            except Exception:                    # noqa: BLE001
                segpng = None
        if not segpng and sp and not had_seg and H.html:   # 앨범에 이번 분기 사업부가 빠졌었다 — 채운 그림을 답장에(9830, 10/30)
            try:
                segpng = (shot.render(dict({k: v for k, v in ev.items() if not k.startswith("_")}, onlySeg="segchart")) or [None])[0]
            except Exception:                    # noqa: BLE001
                segpng = None
        segpng = segpng or gpng
        if text or segpng:
            TG.reply(ids, text or f"<b>{html.escape(ev['name'])}</b> 사업부별 매출(공시 원문 AI 판독)", segpng)
        log("답장", key, "글" if text else "-", "AI 표" if segpng else "-",
            "| 숫자:", (b.get("key") or "")[:80], "| 왜:", ((b.get("why") or [""])[0])[:80])


# ── 사업부별 매출 — 보도자료 표를 AI 가 읽은 것을 사이트 부문 막대에 잇는다 ─────
# 미국 부문 자료는 10-Q(XBRL)가 나와야 생기는데 그게 며칠~몇 주 늦다. 회원님(10/30): "3분기 실적은
# 가져오는데 왜 3분기 브레이크다운은 못 가져오냐." 실적 발표 보도자료에 부문 표가 이미 있으므로
# 그걸 읽어 /data/segs_ai.json 에 담고, 수집 루프가 /api/segs 를 받아 빌드가 잇는다(build.py merge_seg_ai).
SEGAI_PATH = DATA / "segs_ai.json"
SEGAI_LOCK = threading.Lock()
try:
    SEGAI = json.loads(SEGAI_PATH.read_text())
except (OSError, ValueError):
    SEGAI = {}


# 회사의 '지금 기준' 부문 시계열. 두 길로 모인다 — (1) 보도자료마다 이번·전년 같은 분기 두 칸,
# (2) 설명자료·투자자 발표자료의 분기별 사업부 추이 표(여러 열을 통째로). 네 칸이 넘으면 사이트 막대를 대신한다.
# 회원님(10/30): "이번 분기만 따로 보는 건 의미가 없다. 시계열이 중요하다." · "공시랑 IR 자료에 넘치는 게 자료다."
SER_PATH = DATA / "segs_series.json"
try:
    SER = json.loads(SER_PATH.read_text())
except (OSError, ValueError):
    SER = {}


def prev_year(label):
    m = re.match(r"(\d)Q(\d\d)$", label or "")
    return f"{m.group(1)}Q{int(m.group(2)) - 1:02d}" if m else None


def _ser_put(key, cur, items):
    """items: [(라벨, 이름, 값)] — 닮은 이름은 같은 부문으로 잇는다."""
    from difflib import SequenceMatcher
    norm = lambda x: re.sub(r"[\s·,&()\-]|및|부문|사업", "", x.lower())   # noqa: E731
    with SEGAI_LOCK:
        r = SER.setdefault(key, {"names": [], "pts": {}, "cur": cur})
        for lab, n, v in items:
            if not lab or v is None:
                continue
            hit = next((x for x in r["names"] if norm(x) == norm(n)
                        or SequenceMatcher(None, norm(x), norm(n)).ratio() >= 0.8), None)
            if not hit:
                r["names"].append(n)
                hit = n
            r["pts"].setdefault(lab, {})[hit] = v
        put_file(SER_PATH, json.dumps(SER, ensure_ascii=False))


def ser_add(key, label, b, cur):
    """보도자료 한 장 -> 이번 분기·전년 같은 분기 두 칸."""
    sc = b.get("scale") or 0
    if not sc or not b.get("segs") or re.search(r"누계|9|6개월|반기|연간|12", b.get("basis") or ""):
        return
    items = []
    for x in b["segs"]:
        items.append((label, x["n"], x["v"] * sc if x.get("v") is not None else None))
        items.append((prev_year(label), x["n"], x["p"] * sc if x.get("p") is not None else None))
    _ser_put(key, cur, items)


def ser_add_q(key, b, cur):
    """설명자료의 분기별 사업부 추이 표(여러 열) -> 그 분기들 전부."""
    sc = b.get("scale") or 0
    if not sc or not b.get("segq"):
        return 0
    items = []
    for col in b["segq"]:
        lab = q_label_end(col["end"])
        items += [(lab, n, v * sc) for n, v in col["vals"].items()]
    _ser_put(key, cur, items)
    log("분기 추이 표", key, len(b["segq"]), "분기")
    return len(b["segq"])


def seg_names_now(seg):
    """사이트 부문 막대에서 마지막 칸에 값이 있는 이름 — 지금 쓰는 기준."""
    if not seg or not seg.get("pts"):
        return None
    last = seg["pts"][-1]
    return [n for i, n in enumerate(seg.get("names") or []) if i + 1 < len(last) and last[i + 1] is not None] or None


def ytd_months(basis):
    """'9개월 누계'·'중간기(6개월)'·'반기'·'연간' -> 누계 개월 수. 분기 단독이면 3, 모르면 0."""
    m = re.search(r"(\d+)\s*개월", basis or "")
    if m:
        return int(m.group(1))
    if re.search(r"반기|중간|상반기|上期|中間", basis or ""):
        return 6
    if re.search(r"연간|통기|通期", basis or ""):
        return 12
    return 0 if re.search(r"누계", basis or "") else 3


def prev_q(label):
    m = re.match(r"(\d)Q(\d\d)$", label or "")
    if not m:
        return None
    q, y = int(m.group(1)), int(m.group(2))
    return f"{q - 1}Q{y:02d}" if q > 1 else f"4Q{y - 1:02d}"


def ytd_to_quarter(b, seg, label, months):
    """누계 부문 값 -> 이번 분기 단독. 앞 분기들(같은 회계연도)의 사이트 부문 값을 이름으로 맞춰 뺀다."""
    if not seg or not seg.get("pts"):
        return None
    from difflib import SequenceMatcher
    norm = lambda x: re.sub(r"[\s·,&()\-]|및|부문|사업", "", x.lower())   # noqa: E731
    rows = {p[0]: p for p in seg["pts"]}
    names = seg.get("names") or []
    need, lab = [], label
    for _ in range(months // 3 - 1):
        lab = prev_q(lab)
        if lab not in rows:
            return None
        need.append(rows[lab])
    out = []
    for x in b["segs"]:
        n = max(names, key=lambda m: SequenceMatcher(None, norm(m), norm(x["n"])).ratio(), default=None)
        if not n or SequenceMatcher(None, norm(n), norm(x["n"])).ratio() < 0.6:
            return None
        i = names.index(n) + 1
        prior = [r[i] for r in need]
        if any(v is None for v in prior) or x.get("v") is None:
            return None
        q = x["v"] * (b.get("scale") or 0) - sum(prior)
        if q <= 0:
            return None
        out.append({"n": n, "v": q / (b.get("scale") or 1), "y": None, "p": None})
    return dict(b, segs=out, basis="3개월(누계에서 앞 분기를 빼서)")


def seg_ai_try(ev, b, seg, point=None):
    """AI 판독 부문 표를 받아들일지. 이름이 사이트와 맞고, 합이 그 분기 총매출과 아귀가 맞을 때만."""
    p = point or ev.get("point")
    if not p or not b.get("segs") or not b.get("scale"):
        return None
    basis = b.get("basis") or ""
    if ev["mkt"] == "hk":
        return None
    ytd = ytd_months(basis)
    if ytd and ytd > 3:
        # 일본 설명자료는 대개 누계(6·9·12개월)다. 같은 회계연도의 앞 분기들을 우리가 갖고 있으면
        # 빼서 이번 분기 단독으로 되돌린다 — 없으면 못 쓴다(누계를 분기 칸에 앉히면 막대가 부푼다).
        b = ytd_to_quarter(b, seg, p[0], ytd)
        if not b:
            log("AI 부문 누계라 못 씀", ev["key"], basis)
            return None
    if seg and seg.get("pts") and seg["pts"][-1][0] == p[0]:
        return None                              # 그 분기가 이미 있다(공식 자료) — 손대지 않는다
    vals = {x["n"]: x["v"] * b["scale"] for x in b["segs"] if x.get("v") is not None}
    yoy = {x["n"]: x.get("y") for x in b["segs"]}
    raw_vals = dict(vals)
    alt = False                                  # 사이트 막대와 기준이 달라 못 잇는 것 — '이번 분기 표'로 따로 싣는다
    now = seg_names_now(seg)
    if now:
        # AI 가 이름을 줄이거나 조금 바꿔 쓴다(Waters Analytical and Material). 사이트 이름마다
        # 가장 닮은 AI 이름을 하나씩 짝짓는다 — 글자 그대로·포함·닮음 0.6 이상.
        from difflib import SequenceMatcher
        norm = lambda x: re.sub(r"[\s·,&()\-]|and|부문|사업", "", x.lower())   # noqa: E731
        left, mapped = dict(vals), {}
        for n in now:
            best = max(left, key=lambda a: (norm(a) == norm(n), norm(n) in norm(a) or norm(a) in norm(n),
                                            SequenceMatcher(None, norm(a), norm(n)).ratio()), default=None)
            if best is None:
                continue
            ok = (norm(best) == norm(n) or (min(len(norm(best)), len(norm(n))) >= 4 and
                  (norm(n) in norm(best) or norm(best) in norm(n)))
                  or SequenceMatcher(None, norm(best), norm(n)).ratio() >= 0.6)
            if ok:
                mapped[n] = left.pop(best)
        vals = dict(mapped, **{k: v for k, v in left.items() if k not in mapped})
        hit = [n for n in now if n in mapped]
        if len(hit) < max(2, round(len(now) * 0.6)):
            log("AI 부문 따로(이름 다름)", ev["key"], list(raw_vals)[:6], "사이트", now[:6])
            alt = True
            names, row = list(raw_vals), list(raw_vals.values())
        else:
            names, row = now, [vals.get(n) for n in now]
    else:
        alt = True                               # 사이트에 부문 막대가 없다 — 한 칸짜리 막대는 못 그린다
        names, row = list(vals), list(vals.values())
    tot, rev = sum(v for v in row if v), p[1]
    if not rev or not (0.85 <= tot / rev <= 1.6):
        log("AI 부문 거절(합)", ev["key"], round(tot / 1e6), "총매출", rev and round(rev / 1e6))
        return None
    rec = {"label": p[0], "names": names, "vals": row, "ts": now_iso(), "src": ev.get("url", ""),
           "cur": ev.get("cur") or {"us": "USD", "jp": "JPY", "hk": "HKD"}[ev["mkt"]],
           "y": [yoy.get(n) for n in names] if alt else None}
    if alt:
        rec["alt"] = 1
        ser_add(ev["key"], p[0], b, rec["cur"])
    with SEGAI_LOCK:
        SEGAI[ev["key"]] = rec
        put_file(SEGAI_PATH, json.dumps(SEGAI, ensure_ascii=False))
    log("AI 부문 받음", ev["key"], p[0], len(names), "개", "(따로)" if alt else "")
    return None if alt else rec


def segfill(n, only=None):
    """이미 이번 분기를 발표했는데 부문이 뒤처진 미국 회사 — 보도자료를 다시 읽어 메운다. **시총 큰 순**(인텔이 뒤로 밀렸다, 10/30).
    only: 이 종목들만(예: {"us:INTC"}) — 이미 있어도 다시 읽는다."""
    if sec_busy():
        log("SEC 가 느림 — 옛 이력 메우기 쉰다", 'segfill')
        return
    import scrape_pr_us as pr
    with H.lock:
        fin, segs = H.D.get("fin", {}), H.D.get("seg", {})          # 읽기만 — 새로 받으면 통째로 바뀌지 고쳐지지 않는다
    newest = {}
    for k, f in fin.items():
        if k.startswith("us:") and f.get("points"):
            newest[k] = f["points"][-1]
    import collections
    # 가장 흔한 최신 분기 — 최댓값을 쓰면 라벨이 엉뚱한 한 종목(2Q31)에 끌려간다.
    cnt = collections.Counter(p[0] for p in newest.values())
    ok = [lab for lab, c in cnt.items() if c >= 50 and re.match(r"\dQ\d\d$", lab)]
    top = max(ok, key=lambda l: (l[2:], l[0])) if ok else None   # 50곳 넘게 낸 가장 새 분기 = 이번 시즌
    rev_map = {v: k for k, v in cik_ticker().items()}
    todo = []
    for k, p in newest.items():
        s = segs.get(k)
        if only is not None:
            if k not in only:
                continue
        elif p[0] != top or (s and s.get("pts") and s["pts"][-1][0] == top) or (k in SEGAI and SEGAI[k].get("label") == top) \
                or sf_recent(k, top):
            continue
        cik = rev_map.get(k[3:].replace(".", "-"))
        if cik:
            todo.append((k, cik, p))
    with H.lock:
        capk = {k: max((r[11] or 0) for r in H.rows_by_key.get(k) or [[0] * 12]) for k, _, _ in todo}
    todo = sorted(todo, key=lambda t: -capk.get(t[0], 0))[:n]
    if only is None:
        sf_mark([t[0] for t in todo], top)
    log("부문 메우기 시작", len(todo), "종목", top)
    got = [0]

    def one(item):
        k, cik, p = item
        try:
            hit = pr.latest_earnings_8k(cik)
            raw = lu.ex99_html(cik, hit[0]) if hit else None
            if not raw:
                return
            names = seg_names_now(segs.get(k))
            b = brief.why(k[3:], brief.us_text(raw), names=names)
            if b:
                ser_add_q(k, b, "USD")
                seg_ai_try({"key": k, "mkt": "us", "url": "", "cur": "USD"}, b, segs.get(k), [p[0], p[1]])
                if k in SEGAI:
                    got[0] += 1
        except Exception as e:                                   # noqa: BLE001
            log("부문 메우기 실패", k, repr(e)[:120])
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    log("부문 메우기 끝", got[0], "/", len(todo))


def serfill(n, back=4):
    """기준이 달라 못 이은 미국 회사 — 지난 실적 보도자료 네 장을 읽어 지금 기준 시계열(8분기)을 만든다."""
    if sec_busy():
        log("SEC 가 느림 — 옛 이력 메우기 쉰다", 'serfill')
        return
    import scrape_pr_us as pr
    with H.lock:
        fin = H.D.get("fin", {})
    rev_map = {v: k for k, v in cik_ticker().items()}
    todo = [k for k, r in list(SEGAI.items()) if k.startswith("us:") and r.get("alt")
            and len((SER.get(k) or {}).get("pts") or {}) < 8][:n]
    log("부문 시계열 만들기 시작", len(todo), "종목")
    done = [0]

    def one(k):
        cik = rev_map.get(k[3:].replace(".", "-"))
        f = fin.get(k) or {}
        labs = [p[0] for p in f.get("points") or []]
        cur = SEGAI[k].get("label")
        if not cik or cur not in labs:
            return
        try:
            blob = pr.get(pr.SUBS.format(cik=cik), binary=False)
            rec = json.loads(blob)["filings"]["recent"] if blob else {}
        except Exception:                                        # noqa: BLE001
            return
        accs = [a.replace("-", "") for a, fm, it in zip(rec.get("accessionNumber", []), rec.get("form", []),
                                                       rec.get("items", [])) if fm == "8-K" and "2.02" in (it or "")]
        i0 = labs.index(cur)
        for j, acc in enumerate(accs[:back]):
            if i0 - j < 0:
                break
            lab, rev = labs[i0 - j], f["points"][i0 - j][1]
            try:
                raw = lu.ex99_html(cik, acc)
                if not raw:
                    continue
                b = brief.why(k[3:], brief.us_text(raw) + us_extra_text(cik, acc), names=(SER.get(k) or {}).get("names"))
            except Exception as e:                               # noqa: BLE001
                log("시계열 실패", k, repr(e)[:100])
                continue
            if not b:
                continue
            ser_add_q(k, b, "USD")
            if b.get("segs") and b.get("scale"):
                tot = sum((x["v"] or 0) * b["scale"] for x in b["segs"])
                if rev and 0.85 <= tot / rev <= 1.6:             # 그 분기 총매출과 맞는 장만
                    ser_add(k, lab, b, "USD")
        if len((SER.get(k) or {}).get("pts") or {}) >= 4:
            done[0] += 1
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    log("부문 시계열 만들기 끝", done[0], "/", len(todo))


def guidefill_us(n, back=8):
    """미국 — 지난 실적 보도자료 여덟 장의 연간 전망을 한 번에 읽어 가이던스 변천을 쌓는다(시총 큰 순)."""
    if sec_busy():
        log("SEC 가 느림 — 옛 이력 메우기 쉰다", 'guidefill_us')
        return
    import scrape_pr_us as pr
    caps = H.caps("us:")
    rev_map = {v: k for k, v in cik_ticker().items()}
    todo = [k for k, c in sorted(caps.items(), key=lambda x: -x[1])
            if c * 1e9 * float(H.D.get("usdKrw") or 1400) >= MIN_KRW and not TG_OUT_IND.search(H.ind.get(k, "") or "")
            and k[3:] not in GU.own][:n]
    log("미국 가이던스 이력 시작", len(todo), "종목")
    done = [0]

    def one(k):
        cik = rev_map.get(k[3:].replace(".", "-"))
        if not cik:
            return
        try:
            rec = json.loads(pr.get(pr.SUBS.format(cik=cik), binary=False) or "{}")["filings"]["recent"]
        except Exception:                                        # noqa: BLE001
            return
        hits = [(a.replace("-", ""), d) for a, fm, it, d in zip(rec.get("accessionNumber", []), rec.get("form", []),
                                                               rec.get("items", []), rec.get("filingDate", []))
                if fm == "8-K" and "2.02" in (it or "")][:back]
        docs = []
        for acc, d in hits:
            try:
                t = pr.press_release(cik, acc)
            except Exception:                                    # noqa: BLE001
                t = None
            if t:
                docs.append((d, t))
        got = brief.us_guide(k[3:], list(reversed(docs))) if docs else []
        for d, g in sorted(got, key=lambda x: x[0]):
            GU.put_us(k[3:], d, g)
        if not got:                                              # 연간 전망을 안 내는 회사 — 다시 안 본다
            with GU.lock:
                GU._put(k[3:], "none", "none", None)
        else:
            done[0] += 1
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    log("미국 가이던스 이력 끝", done[0], "/", len(todo))


JH_PATH = DATA / "jphist.json"
JH = {"done": []}
if JH_PATH.exists():                                           # 옛 결산단신 누계(각 10MB 안팎)는 회사별로 디스크에(kv.py). 나머지(다 본 목록)만 메모리에
    _r = subprocess.run([sys.executable, str(Path(__file__).with_name("pack.py")), "jh", DB.path, str(JH_PATH)], capture_output=True, timeout=300)
    if _r.returncode:
        log("옛 결산 이력을 못 읽음 — 빈 것으로 시작", _r.stderr.decode("utf-8", "replace")[-300:])
        keep_broken(JH_PATH)
    else:
        JH = pickle.loads(_r.stdout)
    del _r
JH["seg"], JH["fin"] = (kv.PackedRW(kv.Raw(DB, "JH:" + _g)) for _g in ("seg", "fin"))


def jh_dump():
    return kv.chunks(JH)


def jh_merge(kind, key, upd):
    JH[kind].merge(key, upd)


JH_LOCK = threading.Lock()
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
_yano = {"t": 0.0, "lock": threading.Lock()}


def jp_fin_spans(vals):
    """결산단신 요약 XBRL -> {'시작/종료': {rev, opi, ni}} 누계 실적(예상은 뺀다, 연결 우선). 분기로 되돌리는 건 빌드가 한다."""
    out = {}
    for k, names in (("rev", fj.NAME_REV), ("opi", fj.NAME_OPI), ("ni", fj.NAME_NI)):
        for nm in names:
            hits = [(cid, v, se) for cid, v, se in vals.get(nm, [])
                    if not fj.FORECAST_CTX.search(cid) and fj.DUR_CTX.search(cid) and se and se[0] and se[1]
                    and not fj.NONCONS_CTX.search(cid)]
            if hits:
                for cid, v, (st, en) in hits:
                    out.setdefault(f"{st}/{en}", {})[k] = v
                break
    return out


def jp_old_points(key):
    """옛 결산단신 누계 -> 사이트 차트 점 [이름, 매출, 영업이익] (같은 시작일의 앞 누계를 빼 분기로). build.py 의 jp_old_fin 과 같은 셈."""
    with JH_LOCK:
        spans = dict(JH["fin"].get(key) or {})
    mon = lambda a, b: (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1   # noqa: E731
    by = {}
    for span, row in spans.items():
        st, _, en = span.partition("/")
        if st and en and row.get("rev"):
            by.setdefault(st, []).append((en, row))
    q = {}
    for st, lst in by.items():
        lst.sort()
        prev = None
        for en, row in lst:
            m = mon(st, en)
            if m == 3:
                q[en] = row
            elif prev and mon(st, prev[0]) == m - 3:
                q[en] = {k: (row[k] - prev[1][k]) if row.get(k) is not None and prev[1].get(k) is not None else None
                         for k in ("rev", "opi")}
            prev = (en, row)
    # 분기 이름은 **기간 한가운데 달**로 매긴다 — 사이트(build.py q_label)와 같은 규칙. 끝난 달로 매기면 1월 결산 회사의 5~7월 분기가
    # 「3Q26」이 되어 사이트의 「2Q26」(같은 분기) 옆에 한 칸 더 섰다(11/04 재팬아이웨어 3Q26 = 2Q26).
    def lab(en):
        y, m = int(en[:4]), int(en[5:7]) - 1
        if m == 0:
            y, m = y - 1, 12
        return f"{(m + 2) // 3}Q{y % 100:02d}"
    return [[lab(en), q[en]["rev"], q[en].get("opi")]
            for en in sorted(q) if q[en].get("rev") and q[en]["rev"] > 0]


REV_TITLE = re.compile(r"業績予想.{0,12}修正|業績予想値.{0,6}修正")


_LQ = {}


def _yq(sym):
    """야후 차트 API 한 번 — (가격, 통화, 시각). 1분 동안은 받아 둔 값을 쓴다."""
    hit = _LQ.get(sym)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    j = json.loads(http_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=1d",
                            ua=BROWSER_UA, timeout=10))
    m = ((j.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
    val = (m.get("regularMarketPrice"), m.get("currency"), m.get("regularMarketTime"))
    _LQ[sym] = (time.time(), val)
    return val


def live_quote(mkt, code):
    """상세창 시총을 **지금** 값으로(회원님 11/01: "시총 최대한 실시간으로, 모든 국가"). 지금 주가와 원화 환율만 준다 —
    주식 수는 사이트가 연간 표 소스(시총÷주가)에서 꺼내 곱한다. 못 받으면 빈 것(사이트는 빌드 때 시총을 쓴다)."""
    sym = {"us": code.replace(".", "-"), "jp": code + ".T", "hk": code.lstrip("0").zfill(4) + ".HK"}.get(mkt)
    if not sym:
        return {}
    try:
        px, cur, t = _yq(sym)
        usd = _yq("KRW=X")[0]
        fx = usd if cur == "USD" else _yq(f"{cur}KRW=X")[0]
        if not (px and usd and fx):
            return {}
        hm = datetime.fromtimestamp(t, KST).strftime("%m/%d %H:%M") if t else ""
        return {"px": px, "cur": cur, "fx": fx, "usd": usd, "t": hm}
    except Exception as e:                                       # noqa: BLE001
        log("실시간 주가 실패", mkt, code, repr(e)[:80])
        return {}


_PXC = {}                                        # 종목 -> (받은 때, JSON 글)
_PX_LOCK = threading.Lock()
PX_WEB = threading.Lock()                        # 사이트 상세창(/api/px)이 부르는 몫은 한 번에 하나 — 속보와 같은 SEC 줄을 쓴다


def px_keep(key, out):
    """받은 주가를 한 시간만, 많아야 50곳 — 안 지워서 96MB 까지 불어 있었다(12/24 /api/memx 1등)."""
    now_ = time.time()
    with _PX_LOCK:
        _PXC[key] = (now_, json.dumps(out).encode())
        for k in sorted(_PXC, key=lambda k: _PXC[k][0])[:-50] + [k for k, v in _PXC.items() if now_ - v[0] > 3600]:
            _PXC.pop(k, None)


def px_hit(key):
    """한 시간 안에 받아 둔 주가 — 없으면 None."""
    hit = _PXC.get(key)
    return json.loads(hit[1]) if hit and time.time() - hit[0] < 3600 else None


def price_history(key, sec=True):
    """상세창 주가 차트(회원님 11/01) — 10년치 일별 종가 + 실적 발표일과 그 시각(장전·장중·장후).
    주가는 야후 차트 API. 발표일: 미국 SEC 8-K Item 2.02 접수 시각 · 일본 TDnet 결산단신 공시 시각(yanoshin) ·
    그 밖은 우리 캘린더 줄. 반응은 사이트가 셈한다(장후 = 발표일 종가→다음 날 종가, 장전 = 전날→발표일, 장중 = 전날→다음 날).
    한 시간 동안은 받아 둔 것을 쓴다. sec=False 면 SEC 에 안 묻고 미국 발표일도 캘린더 줄로만."""
    hit = px_hit(key)
    if hit is not None:
        return hit
    import scrape_pr_us as pr
    mkt, _, code = key.partition(":")
    sym = {"us": code.replace(".", "-"), "jp": code + ".T", "hk": code.lstrip("0").zfill(4) + ".HK"}.get(mkt)
    if not sym:
        return {}
    j = json.loads(http_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=10y&interval=1d&events=div%2Csplits",
                            ua=BROWSER_UA, timeout=20))
    r = ((j.get("chart") or {}).get("result") or [{}])[0]
    cut = unsplit(r)                                     # 야후가 주식분할을 안 고친 옛 시세(시마무라 3대1 이 「2년 -62.9%」로 나갔다 — 12/24)
    if cut:
        log("주가: 분할 앞 시세를 고침", key, cut)
    tz = ZoneInfo((r.get("meta") or {}).get("exchangeTimezoneName") or "UTC")
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    cl = q.get("close") or []
    n_ = len(cl)
    op, hi_, lo_, vo = (q.get(k) or [None] * n_ for k in ("open", "high", "low", "volume"))
    # [날짜, 종가, 시, 고, 저, 거래량] — 종가가 둘째 자리 그대로라 옛 그림(선)도 깨지지 않는다. 봉은 사이트가 주·월로 묶는다(11/03)
    pts = []
    for t, c, o, h, l, v in zip(r.get("timestamp") or [], cl, op, hi_, lo_, vo):
        if c is None:
            continue
        o = c if o is None else o
        h = max(c, o) if h is None else h
        l = min(c, o) if l is None else l
        pts.append([datetime.fromtimestamp(t, tz).strftime("%Y-%m-%d"), round(c, 4), round(o, 4), round(h, 4), round(l, 4), int(v or 0)])
    ev = {}

    def put(dt_local):                                   # 거래소 현지 시각 -> (날짜, 장전/장중/장후)
        hm = dt_local.hour * 60 + dt_local.minute
        d = dt_local.strftime("%Y-%m-%d")
        if mkt == "jp":
            o, c = 9 * 60, (15 * 60 + 30) if d >= "2024-11-05" else 15 * 60     # 도쿄는 2024-11-05 부터 15:30 마감
        else:
            o, c = 9 * 60 + 30, 16 * 60
        ev[d] = "pre" if hm < o else "post" if hm >= c else "intra"
    try:
        if mkt == "us" and sec:
            cik = {v: k for k, v in cik_ticker().items()}.get(code.replace(".", "-"))
            if cik:
                sub = json.loads(pr.get(pr.SUBS.format(cik=cik), timeout=20, binary=False))      # 느리면 발표일 없이 주가만
                recs = [sub["filings"]["recent"]]
                for f in (sub["filings"].get("files") or [])[:2]:      # 오래된 공시(10년치)
                    try:
                        recs.append(json.loads(pr.get("https://data.sec.gov/submissions/" + f["name"], timeout=20, binary=False)))
                    except Exception:                    # noqa: BLE001
                        pass
                for rc in recs:
                    for fm, it, acc in zip(rc.get("form", []), rc.get("items", []), rc.get("acceptanceDateTime", [])):
                        if fm == "8-K" and "2.02" in (it or "") and acc:
                            put(datetime.fromisoformat(acc.replace("Z", "+00:00")).astimezone(ET))
        elif mkt == "jp":
            with _yano["lock"]:
                wait = 0.4 - (time.time() - _yano["t"])
                if wait > 0:
                    time.sleep(wait)
                _yano["t"] = time.time()
            yj = json.loads(http_get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300",
                                     ua=BROWSER_UA, timeout=30))
            for it in (yj.get("items") or []):
                t = it.get("Tdnet", it)
                ttl = t.get("title") or ""
                if fj.TANSHIN.search(ttl) and not fj.NOT_TANSHIN.search(ttl) and t.get("pubdate"):
                    put(datetime.fromisoformat(t["pubdate"][:19]).replace(tzinfo=JST))
    except Exception as e:                               # noqa: BLE001
        log("주가 차트 발표일 실패", key, repr(e)[:100])
    with H.lock:
        rows = list(H.rows_by_key.get(key, []))
    for row in rows:                                      # 캘린더 줄 — 위에서 못 얻은 날만(홍콩은 이것뿐)
        if row[0] and row[0] not in ev and row[0] <= datetime.now(tz).strftime("%Y-%m-%d"):
            tm = row[10] if re.match(r"\d\d:\d\d$", str(row[10] or "")) else ""
            if len(row) > 14 and row[14] and row[12] and re.match(r"\d\d:\d\d$", str(row[13] or "")):
                # 실제 공시 시각(한국 시각으로 실려 있다 — 홍콩 HKEXnews·일본 TDnet·미국 8-K) -> 거래소 현지 시각
                put(datetime.fromisoformat(row[12] + "T" + row[13]).replace(tzinfo=KST).astimezone(tz))
            elif tm:
                put(datetime.fromisoformat(row[0] + "T" + tm).replace(tzinfo=tz))
            else:
                ev[row[0]] = {"장전": "pre", "장후": "post", "장중": "intra"}.get(row[10] or "", "post" if mkt == "us" else "intra")
    out = {"cur": (r.get("meta") or {}).get("currency"), "pts": pts,
           "ev": [[d, w] for d, w in sorted(ev.items()) if pts and d >= pts[0][0]]}
    if sec or mkt != "us":                                       # 발표일을 덜 채운 것은 안 받아 둔다 — 다음에 물으면 다시
        px_keep(key, out)
    return out


def jphist(n, since="2017-01-01", only_rev=False, gp_only=False):
    """일본 옛 결산단신을 통째로 — 가이던스 변천(연간 예상)과 부문 누계(2024년부터 비던 3·4분기)를 같이 채운다.
    목록은 yanoshin TDnet API(2009년치부터, 문서번호·XBRL 이름), 파일은 JPX 공시 보관소(약 5~6년,
    www2.jpx.co.jp/disc/{코드}0/{파일}). TDnet 은 한 달만 남기고 InvestingWiki 는 하루 8천 건 한도라 직접 받는다."""
    caps = {k[3:]: c for k, c in H.caps("jp:").items()}
    # gp_only(12/21): 이미 다 읽은 옛 결산단신을 매출총이익(첨부 손익계산서)만 보태러 다시 읽는다 — 가이던스·부문은 안 건드린다
    dk, wk = ("done_gp", "want_gp") if gp_only else ("done_rev", "want_rev") if only_rev else ("done", "want")
    done = set(JH.get(dk) or [])
    JH[wk] = max(JH.get(wk) or 0, min(n, len(caps)))
    todo = [c for c, _ in sorted(caps.items(), key=lambda x: -x[1]) if c not in done][:n]
    log("일본 옛 결산단신 시작", len(todo), "종목")
    got = [0, 0, "9999"]                                         # 종목 · 문서 · 받은 가장 옛 공시일

    def listing(code):
        with _yano["lock"]:                                      # 한 사람이 돌리는 무료 API — 1초에 한 번
            wait = 0.4 - (time.time() - _yano["t"])
            if wait > 0:
                time.sleep(wait)
            _yano["t"] = time.time()
        j = json.loads(http_get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300&hasXBRL=1",
                                ua=BROWSER_UA, timeout=30))
        return [it.get("Tdnet", it) for it in (j.get("items") or [])]

    def one(code):
        try:
            items = listing(code)
        except Exception as e:                                   # noqa: BLE001
            log("옛 결산단신 목록 실패", code, repr(e)[:120])
            return
        ok = lambda t: (fj.TANSHIN.search(t) and not fj.NOT_TANSHIN.search(t)) or REV_TITLE.search(t)   # noqa: E731
        items = sorted((it for it in items if (it.get("pubdate") or "")[:10] >= since and it.get("url_xbrl")
                        and ok(it.get("title") or "") and (not only_rev or REV_TITLE.search(it.get("title") or ""))),
                       key=lambda it: it["pubdate"])
        seg, fin, gps = {}, {}, {}
        for it in items:
            fn = it["url_xbrl"].rsplit("/", 1)[-1]
            try:
                blob = http_get(f"https://www2.jpx.co.jp/disc/{code}0/{fn}", ua=BROWSER_UA, timeout=60, binary=True)
            except Exception:                                    # noqa: BLE001
                continue                                         # 보관소에 없는 옛 파일(404)
            try:
                vals = fj.read_summary(blob)
                for span, g in fj.read_gp(blob).items():         # 매출총이익(첨부 손익계산서) — 실적 차트 GPM(회원님 12/21)
                    gps.setdefault(span, g)
                if gp_only:
                    for span, row in jp_fin_spans(vals or {}).items():
                        fin.setdefault(span, row)
                    got[1] += 1
                    continue
                if vals and REV_TITLE.search(it.get("title") or ""):      # 업적예상 수정 — 결산단신 사이의 가이던스 변화
                    fc = [r for r in fj.forecasts_from(vals) if r["kind"] == "FY" and r.get("cons") and not r.get("base")]
                    if fc:
                        GD.add_rev(code, max(fc, key=lambda r: r["end"]), it["pubdate"][:10])
                    got[1] += 1
                    continue
                if vals:
                    GD.add(code, fj.forecast_from(vals), it["pubdate"][:10])
                    guide_q_from(code, vals, it["pubdate"][:10], quiet=True)     # 다음 분기(누계) 예상 이력도
                for st, en, row in fj.read_segments(blob):
                    seg[f"{st}/{en}"] = row
                for span, row in jp_fin_spans(vals or {}).items():
                    fin.setdefault(span, row)
                got[1] += 1
                got[2] = min(got[2], it["pubdate"][:10])
            except Exception:                                    # noqa: BLE001
                continue
        for span, g in gps.items():
            if span in fin:
                fin[span] = dict(fin[span], gp=g)
        with JH_LOCK:
            if seg:
                jh_merge("seg", "jp:" + code, seg)
            if fin:
                old = JH["fin"].get("jp:" + code) or {}
                jh_merge("fin", "jp:" + code, {sp: dict(old.get(sp) or {}, **row) for sp, row in fin.items()})
            JH.setdefault(dk, []).append(code)
            got[0] += 1
            if got[0] % 10 == 0:
                put_file(JH_PATH, jh_dump())
                log("옛 결산단신", got[0], "/", len(todo), "종목 · 문서", got[1], "· 가장 옛", got[2])
    with ThreadPoolExecutor(10) as ex:                           # 회원님(10/30): "빠릿빠릿하게" — 파일은 JPX, 목록만 yanoshin
        list(ex.map(one, todo))
    with JH_LOCK:
        put_file(JH_PATH, jh_dump())
    log("일본 옛 결산단신 끝", got[0], "종목 · 문서", got[1])


def irhist(since="2018-01-01"):
    """결산단신엔 전망이 없고 설명자료(IR 덱)에만 다음 분기 전망을 싣는 회사(르네사스형) — 옛 덱까지 읽어 분기 가이던스 이력을.
    대상은 'NOG'(연간 전망 없음)이면서 시총 1조 원 이상. 덱 한 장에 AI 한 번이라 대상은 좁게, 본 덱은 JH["done_ir"] 로 건너뛴다."""
    rows = H.rows_by_key
    fx = float(H.D.get("usdKrw") or 1400)
    caps = {k[3:]: c for k, c in H.caps("jp:").items()}
    todo = sorted((c for c in NOG if caps.get(c, 0) * 1e9 * fx >= 1e12), key=lambda c: -caps.get(c, 0))
    done = set(JH.get("done_ir") or [])
    log("IR 덱 옛 전망 시작", len(todo), "종목")
    n_doc = n_got = 0
    for code in todo:
        try:
            j = json.loads(http_get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300",
                                    ua=BROWSER_UA, timeout=30))
        except Exception as e:                                   # noqa: BLE001
            log("IR 덱 목록 실패", code, repr(e)[:100])
            continue
        items = [it.get("Tdnet", it) for it in (j.get("items") or [])]
        t_ok = lambda t: ((IR_TITLE.search(t) and re.search(r"決算|四半期|Results|Earnings", t))   # noqa: E731
                          or re.match(r"\s*業績予想に関するお知らせ", t))       # 르네사스는 다음 분기 전망을 이 공시로 따로 낸다
        items = sorted((it for it in items if (it.get("pubdate") or "")[:10] >= since and t_ok(it.get("title") or "")
                        and (it.get("document_url") or "").lower().endswith(".pdf")), key=lambda it: it["pubdate"])
        name = next((r[2] for r in rows.get("jp:" + code, []) if r[2]), code)
        for it in items:
            pn = it["document_url"].rsplit("/", 1)[-1]
            if pn in done:
                continue
            day = it["pubdate"][:10]
            pdf = None
            for url in (f"https://www2.jpx.co.jp/disc/{code}0/" + pn,
                        f"https://finance-frontend-pc-dist.west.edge.storage-yahoo.jp/disclosure/{day.replace('-', '')}/{pn[4:]}",
                        "https://www.release.tdnet.info/inbs/" + pn):
                try:
                    pdf = http_get(url, ua=BROWSER_UA, timeout=40, binary=True)
                    break
                except Exception:                                # noqa: BLE001
                    continue
            n_doc += 1
            nq = None
            if pdf:
                try:
                    nq = brief.next_q_from_text(name, brief.hk_text(pdf)[:20000])
                except Exception as e:                           # noqa: BLE001
                    log("IR 덱 읽기 실패", code, repr(e)[:100])
            if nq:
                rec = {"start": "", "end": nq["end"] + "-28", "rev": nq.get("rev"), "opi": nq.get("op"), "ni": None, "months": 3, "kind": "Q1"}
                if GQ.add(code, rec, None, day, src="ir"):
                    n_got += 1
            with JH_LOCK:
                JH.setdefault("done_ir", []).append(pn)
                done.add(pn)
                if n_doc % 10 == 0:
                    put_file(JH_PATH, jh_dump())
        log("IR 덱 옛 전망", code, name, "덱", len(items))
    with JH_LOCK:
        put_file(JH_PATH, jh_dump())
    log("IR 덱 옛 전망 끝", len(todo), "종목 · 덱", n_doc, "· 분기 전망", n_got)


SF_PATH = DATA / "segfill_tried.json"
try:
    SF_TRIED = dict(json.loads(SF_PATH.read_text()))
except (OSError, ValueError, TypeError):
    SF_TRIED = {}
SF_WAIT = 3 * 86400                                              # 설명자료가 늦게 올라오는 회사가 있어 사흘 뒤엔 한 번 더 본다


def sf_recent(k, label):
    return time.time() - SF_TRIED.get(f"{k}|{label}", 0) < SF_WAIT


def sf_mark(keys, label):
    """부문 메우기에서 한 번 읽어 본 (종목, 분기). 같은 문서를 다시 읽어도 결과가 같아(누계라 못 씀·합 거절)
    2시간마다·재시작마다 AI 를 헛불렀다(11/28: 300곳). 한 번 본 곳은 사흘 쉰다. 손으로 거는 segfill only= 는 상관없다."""
    now_ = time.time()
    SF_TRIED.update({f"{k}|{label}": now_ for k in keys})
    put_file(SF_PATH, json.dumps(SF_TRIED))


def segfill_jp(n):
    """이번 시즌 이미 발표했는데 부문이 없는 일본 회사 — TDnet(한 달 보관)의 결산단신·설명자료를 다시 읽는다."""
    with H.lock:
        fin, segs, rows = H.D.get("fin", {}), H.D.get("seg", {}), H.rows_by_key
    import collections
    newest = {k: f["points"][-1] for k, f in fin.items() if k.startswith("jp:") and f.get("points")}
    cnt = collections.Counter(p[0] for p in newest.values())
    ok = [lab for lab, c in cnt.items() if c >= 30 and re.match(r"\dQ\d\d$", lab)]
    top = max(ok, key=lambda l: (l[2:], l[0])) if ok else None
    cutoff = (datetime.now(JST) - timedelta(days=30)).strftime("%Y-%m-%d")
    todo = []
    for k, p in newest.items():
        s = segs.get(k)
        if p[0] != top or (s and s.get("pts") and s["pts"][-1][0] == top) or k in SEGAI or sf_recent(k, top):   # 빈 pts 에 죽던 것(11/28)
            continue
        days = sorted({r[0] for r in rows.get(k, []) if cutoff <= r[0] <= datetime.now(JST).strftime("%Y-%m-%d")})
        if days:
            todo.append((k, days[-1], p))
    todo.sort(key=lambda t: -max((r[11] or 0) for r in rows.get(t[0], [[0] * 12])))   # 큰 회사부터
    todo = todo[:n]
    sf_mark([t[0] for t in todo], top)
    log("일본 부문 메우기 시작", len(todo), "종목", top)
    got = [0]

    def one(item):
        k, day, p = item
        code = k[3:]
        try:
            lst = []
            for page in (1, 2, 3, 4, 5, 6):
                got_rows = fj.listing(day, page)
                if not got_rows:
                    break
                lst += got_rows
            row = next((r for r in lst if r["code"] == code and r["zip"] and fj.TANSHIN.search(r["title"])), None)
            text = ""
            if row:
                blob = fj.get("https://www.release.tdnet.info/inbs/" + row["zip"], binary=True)
                if blob:
                    text = fj.read_narrative(blob) + "\n\n[세그먼트 정보]\n" + jp_seg_text(blob)
            text += "\n\n[결산 설명자료(IR)]\n" + jp_ir_text(code, day, tries=1)
            if len(text) < 200:
                return
            b = brief.why(code, text, names=seg_names_now(segs.get(k)))
            if b:
                ser_add_q(k, b, "JPY")
                seg_ai_try({"key": k, "mkt": "jp", "url": "", "cur": "JPY"}, b, segs.get(k), [p[0], p[1]])
                if k in SEGAI:
                    got[0] += 1
        except Exception as e:                                   # noqa: BLE001
            log("일본 부문 메우기 실패", k, repr(e)[:120])
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    log("일본 부문 메우기 끝", got[0], "/", len(todo))


def followup(ev):
    """앨범 뒤에 붙는 답장 — 회원님 형식(10/30): 🏢 비즈니스 / 💡 실적 배경 / 🗓 가이던스 / ⚠️ 주의, 사이에 빈 줄."""
    e = html.escape
    b = ev.get("brief") or {}
    if b.get("biz") and not BIZ.get(ev["key"]):
        BIZ[ev["key"]] = b["biz"]
    with H.lock:
        biz = (H.D.get("descKo") or {}).get(ev["key"]) or ""
    biz = "" if ev.get("bizInCap") else (b.get("biz") or biz or "")      # 앨범 글에 이미 실었으면 답장엔 안 쓴다
    out = []

    def sec(title, items):
        items = [x for x in items if x]
        if items:
            out.append("\n".join([title] + [f"• {e(x)}" for x in items]))
    if b.get("key") and not ev.get("point") and not is_rev(ev):
        sec("📊 <b>실적</b>", [b["key"]])
    sec("🏢 <b>비즈니스</b>", [biz.strip().rstrip(".")] if biz else [])
    sec("💡 <b>실적 배경</b>", b.get("why") or [])
    gd = b.get("guide")
    gd = gd if isinstance(gd, list) else [gd] if gd else []
    gl = guide_line(ev)
    if gl or gd:                                    # 첫 줄은 상향·하향·유지 판정 — 숫자는 그 밑에
        out.append("\n".join(["🗓 <b>가이던스</b>"] + ([gl] if gl else []) + [f"• {e(x)}" for x in gd]))
    sec("⚠️ <b>주의</b>", b.get("watch") or [])
    return "\n\n".join(out)


GSTAT = {"상향": "📈", "하향": "📉", "유지": "➡️", "엇갈림": "🔀", "첫 제시": "🆕", "철회": "⛔"}


def guide_status(ev):
    """가이던스가 직전 예상보다 올랐나·내렸나·그대로인가 — 회원님(10/30): "숫자보다 그게 더 중요."
    -> (상태, "매출 +3.0% / 영업이익 +5.1%") 또는 (None, "").
    일본은 결산단신 예상을 직전 예상과 직접 비교하고, 나머지는 AI 가 원문에서 읽은 판정(gstat)을 쓴다."""
    if is_rev(ev):                                               # 예상 수정 공시 — 원문에 직전·새 예상이 나란히 있다
        mv = [(r["n"], rev_move(r)) for r in ev["preInfo"]["rows"] if rev_move(r)]
        ways = {m[0] for _, m in mv} - {0}
        st = "첫 제시" if not mv else "유지" if not ways else "엇갈림" if len(ways) > 1 else "상향" if 1 in ways else "하향"
        return st, " / ".join(f"{n} {m[1]}" for n, m in mv if m[0])
    g = ev.get("guide")
    if g and g.get("prev"):
        diff, signs = [], []
        for n, a, b in zip(("매출", "영업이익", "EPS" if ev["mkt"] == "us" else "순이익"), g["prev"], g["now"]):
            if a and b is not None and a > 0:
                c = (b / a - 1) * 100
                signs.append(1 if c > 0.5 else -1 if c < -0.5 else 0)
                if signs[-1]:
                    diff.append(f"{n} {pct(c)}")
        if signs:
            st = ("유지" if not any(signs) else "상향" if all(x >= 0 for x in signs)
                  else "하향" if all(x <= 0 for x in signs) else "엇갈림")
            return st, " / ".join(diff)
    if g and g.get("stage") == "최초":
        return "첫 제시", ""
    st = ((ev.get("brief") or {}).get("gstat") or "").strip()
    return (st, "") if st in GSTAT else (None, "")


def guide_line(ev):
    st, d = guide_status(ev)
    if not st:
        return ""
    return f"{GSTAT[st]} 가이던스 : <b>{st}</b>" + (f" ({html.escape(d)})" if d else "")


def pct(v):
    return f"{v:+.1f}%".replace("+0.0%", "0%")


def cap_won(ev):
    """시총(원화): 1조 밑은 「1,980억 원」, 1조~10조는 「3.5조 원」, 10조부터 「11조 원」."""
    usd_b = ev.get("cap") or 0
    if not usd_b:
        return ""
    with H.lock:
        krw = usd_b * 1e9 * (H.D.get("usdKrw") or 1400)
    if krw < 1e12:
        return f"{round(krw / 1e8):,}억 원"
    if krw < 1e13:
        return f"{krw / 1e12:.1f}조 원".replace(".0조", "조")
    return f"{round(krw / 1e12):,}조 원"


def oku(v):
    """엔 -> '163억 엔' (1억 밑은 '0.5억 엔')."""
    if v is None:
        return "—"
    x = v / 1e8
    return (f"{x:,.0f}억 엔" if abs(x) >= 100 else f"{x:,.1f}억 엔".replace(".0억", "억"))


def mon_line(ev):
    """월차를 내는 회사 — 결산 카드에 최근 월차 한 줄(회원님 10/30)."""
    with H.lock:
        num = (H.D.get("monthlyNum") or {}).get(ev["code"])
    if not num or not num.get("historyVerified") or not num.get("m"):
        return ""
    r = num["m"][-1]
    if r[2] is None:
        return ""
    base = num.get("historyBase") or num.get("base") or ""
    return f"📅 월 매출 : {r[0].replace('-', '.')} {html.escape(base + ' ' if base else '')}매출 YoY {pct(r[2] - 100)}"


BIZ_PATH = DATA / "biz_ko2.json"                 # 2: 가장 구체적인 제품 이름까지(회원님 10/30)
try:
    BIZ = json.loads(BIZ_PATH.read_text())
except (OSError, ValueError):
    BIZ = {}


def biz_of(ev):
    """이 회사가 무엇을 파는지 한 줄 — 미리 만들어 둔 것(biz_loop), 없으면 사이트 설명의 첫 마디."""
    k = ev["key"]
    if BIZ.get(k):
        return BIZ[k]
    b = (ev.get("brief") or {}).get("biz")
    if b:
        return b
    with H.lock:
        d = (H.D.get("descKo") or {}).get(k) or ""
    # 사이트 설명은 「TOTO. 위생도기·…」처럼 회사 이름으로 시작하는 것이 있다 — 이름만 덩그러니 나왔다(10/30).
    # 이름이 아닌 첫 마디를 쓴다. 쓸 게 없으면 비운다(답장에서 AI 가 채운다).
    names = {ev.get("name", ""), ev.get("orig", ""), ev.get("code", "")}
    parts = [x.strip() for x in re.split(r"[.。]", d or "") if x.strip()]
    parts = [x for x in parts if len(x) >= 6 and x not in names and not any(n and x.startswith(n) and len(x) <= len(n) + 4 for n in names)]
    return parts[0][:40] if parts else ""


def biz_loop():
    """알림에 쓸 '무엇을 파는지 한 줄'을 미리 만들어 둔다 — 시총 큰 순, 30분마다 600곳씩(앨범을 늦추지 않게)."""
    time.sleep(180)
    while True:
        with H.lock:
            desc, dko = H.D.get("desc") or {}, H.D.get("descKo") or {}
            caps, rows = H.caps(""), H.rows_by_key
        keys = [k for k in sorted(set(desc) | set(dko), key=lambda k: -caps.get(k, 0)) if k not in BIZ][:600]
        for i in range(0, len(keys), 30):
            items = {k: f"{(lambda rs: rs[-1][2] or rs[-1][7] if rs else k)(rows.get(k))} | {(dko.get(k) or desc.get(k) or '')[:300]}" for k in keys[i:i + 30]}
            got = brief.biz_lines(items)
            if got:
                BIZ.update(got)
                put_file(BIZ_PATH, json.dumps(BIZ, ensure_ascii=False))
        if keys:
            log("비즈니스 한 줄", len(BIZ), "곳")
        time.sleep(1800)


def caption(ev):
    """회원님이 정한 그대로(10/30):
    🇯🇵 재팬 팃슈엔지니어링 (7774) / 3Q26 실적
    (빈 줄) 💰 시총 : 2,772억 원
    (빈 줄) 🕒실적 발표시간 : 2026.10.30 / 21:30
    (빈 줄) 🔥 숫자 : 매출 +6.0%  / 영업이익 -1.4% / 이익률 13.2%
    회사 이름에 원문 링크를 건다(줄을 늘리지 않으려고)."""
    e = html.escape
    name = f"{e(ev['name'])} ({e(ev['code'])})"
    if ev.get("url"):
        name = f"<a href=\"{e(ev['url'])}\">{name}</a>"
    pre, mon = ev.get("preInfo"), ev.get("mon")
    tail = (f" / {e(pre['what'])}" if pre else f" / {int(mon['period'][5:7])}월 월 매출" if mon
            else f" / {e(ev['point'][0])} 실적" if ev.get("point") else " / 실적 발표")
    head = f"{FLAG[ev['mkt']]} <b>{name}</b>" + tail
    try:                                          # 늦게 잡은 것은 늦었다고 적는다(놓쳤다 메운 것)
        late = (datetime.now(timezone.utc) - datetime.fromisoformat(ev["published"])).total_seconds() / 60
        if late > 30 and not ev.get("replay"):
            head += f" <i>(⏱ {int(late)}분 늦게 잡음)</i>"
    except (KeyError, ValueError):
        pass
    lines = [head]
    bz = biz_of(ev)
    if bz:                                        # 회원님(10/30): 무엇을 파는지 — 시총 위에, 구체적으로
        lines += ["", "🏢 비즈니스", f"• {e(bz)}"]
        ev["bizInCap"] = True
    cw = cap_won(ev)
    if cw:
        lines += ["", f"💰 <b><u>시총 : {cw}</u></b>"]          # 회원님(10/30): 굵게 + 밑줄
    if ev.get("kstTime"):
        lines += ["", f"🕒 {'공시' if pre or mon else '실적발표'} 시간 : {ev['kstDate'].replace('-', '.')} / {ev['kstTime']}"]
    if pre:                                       # 결산단신 전 실적 속보·예상 수정 — 직전 회사 예상 → 이번 숫자
        rs = []
        for r in pre["rows"]:
            now, was = (f"{oku(x[0])[:-2]}~{oku(x[1])}" if x else oku(v) for x, v in ((r.get("range"), r["now"]), (r.get("was"), r.get("prev"))))
            m = rev_move(r)
            rs.append(f"{r['n']} {was} → {now} ({'가운데 값 ' if r.get('range') or r.get('was') else ''}{m[1]})" if m else f"{r['n']} {now}")
        lines += ["", f"🔥 {e(pre['period'])}" + (" · 직전 회사 예상 대비" if any(r.get('prev') for r in pre['rows']) else "")]
        lines += [e(x) for x in rs]
        gl = guide_line(ev)
        if gl:
            lines += ["", gl]
        out = "\n".join(lines)
        return out if len(out) <= 1024 else out[:1000] + "…"
    if mon:
        lines += ["", f"🔥 {e(mon['base'] + ' ' if mon['base'] else '')}매출 YoY : <b>{pct(mon['yoy'])}</b>"
                      + (f" ({e(mon['other'])})" if mon.get("other") else "")]
        return "\n".join(lines)
    ml = mon_line(ev) if ev["mkt"] == "jp" else ""
    if ml:
        lines += ["", ml]
    p = ev.get("point")
    key = []
    if p:
        rev, opi = p[1], p[2]
        if ev.get("yoy") is not None:
            key.append(f"매출 {pct(ev['yoy'])}")
        if ev.get("opiYoy") is not None:
            key.append(f"영업이익 {pct(ev['opiYoy'])}")
        elif ev.get("turn"):
            key.append(ev["turn"])
        if opi is not None and rev:
            key.append(f"이익률 {opi / rev * 100:.1f}%")
    if key:
        lines += ["", "🔥 숫자 : " + e(" / ".join(key))]
    gl = guide_line(ev)
    if gl:
        lines += ["", gl + (" 🚀" if guide_boom(ev) else "")]
    elif ev.get("guideQ") and guide_q_line(ev):
        lines += ["", guide_q_line(ev)]
    elif ev["mkt"] == "jp" and noguide_text(ev["code"]):
        lines += ["", f"🗓 가이던스 : {noguide_text(ev['code'])}"]
    if not p and ev.get("title"):
        lines += ["", e(ev["title"][:160])]
    out = "\n".join(lines)
    return out if len(out) <= 1024 else out[:1000] + "…"


def base_event(mkt, code, name, published_local, tz, src, url, title=""):
    """published_local: 현지 'YYYY-MM-DD HH:MM'."""
    t = datetime.strptime(published_local, "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    k = t.astimezone(KST)
    key = f"{mkt}:{code}"
    with H.lock:
        r = H.row(key, published_local[:10])
    return {
        "id": f"{key}:{published_local}", "key": key, "mkt": mkt, "code": code,
        "name": (r[2] if r else "") or name, "orig": name, "date": published_local[:10],
        "time": published_local[11:], "kstDate": k.strftime("%Y-%m-%d"), "kstTime": k.strftime("%H:%M"),
        "fy": r[3] if r else "", "kind": r[4] if r else "", "sector": r[5] if r else "",
        "cap": r[11] if r else 0, "published": t.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "detected": now_iso(), "src": src, "url": url, "title": title,
    }


# ── 미국 ────────────────────────────────────────────────────────────────
FEED = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={form}&company=&dateb="
        "&owner=include&start=0&count=40&output=atom")
ENTRY = re.compile(r"<entry>(.*?)</entry>", re.S)
_TICK = {"ts": 0, "map": {}}


def cik_ticker():
    if time.time() - _TICK["ts"] > 12 * 3600 or not _TICK["map"]:
        try:
            tk = json.loads(http_get("https://www.sec.gov/files/company_tickers.json", timeout=60))
            m = {}
            for v in tk.values():
                m.setdefault(int(v["cik_str"]), v["ticker"].upper())   # 첫 줄이 보통주
            _TICK.update(ts=time.time(), map=m)
        except Exception as e:                                   # noqa: BLE001
            log("SEC 티커 목록 실패", e)
            if _TICK["map"]:                                     # 옛 표로 가고 10분 뒤 다시 — 부를 때마다 받으려다 감시가 1분씩 멈춘다
                _TICK["ts"] = time.time() - 12 * 3600 + 600
    return _TICK["map"]


def us_period(key, filed):
    """'Sep 2026' 꼴. 캘린더의 결산기가 있으면 그것, 없으면 접수일 앞의 분기말."""
    with H.lock:
        r = H.row(key, filed)
    if r and r[3] and abs((date.fromisoformat(r[0]) - date.fromisoformat(filed)).days) <= 5:
        p = lu.period_of(r[3])
        if p:
            return p
    d = date.fromisoformat(filed) - timedelta(days=20)
    q_end_month = ((d.month - 1) // 3) * 3
    y = d.year if q_end_month else d.year - 1
    q_end_month = q_end_month or 12
    return f"{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[q_end_month - 1]} {y}"


def q_label_end(end):
    """분기 이름은 **기간 한가운데(끝나기 45일 전)** 로 정한다 — 사이트 build.py 의 q_label 과 같은 규칙.
    11/19 BBWI: 10월 말에 끝나는 3분기를 '끝난 달'로 4Q26 이라 불러 작년 **4분기(연말 성수기)** 와 견줬고
    매출 −42% 가 속보에 나갔다. 1·4·7·10월에 분기가 끝나는 회사(소매·엔비디아…)가 전부 한 칸씩 밀려 있었다."""
    if not isinstance(end, date):
        t = str(end)[:10]
        if len(t) == 7:                                          # AI 가 '2025-09' 처럼 달까지만 줄 때 — 그 달 말일(12/02 finish 가 죽었다)
            y, m = int(t[:4]), int(t[5:7])
            end = date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)
        else:
            end = date.fromisoformat(t)
    d = end - timedelta(days=45)
    return f"{(d.month - 1) // 3 + 1}Q{d.year % 100:02d}"


def label_of(period):
    mon, y = period.split()
    mi = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(mon) + 1
    y = int(y)
    last = (date(y + (mi == 12), mi % 12 + 1, 1) - timedelta(days=1))
    return q_label_end(last)


def us_extra_text(cik, acc):
    """같은 8-K 에 붙은 보도자료 말고 다른 첨부(투자자 발표자료 EX-99.2 등, htm·pdf) — 부문 표가 거기 있는 회사가 많다.
    회원님(10/30): "IR 자료도 같이 읽어라." """
    try:
        blob = lu.sec_get(lu.FILES.format(cik=cik, acc=acc), timeout=15, binary=False)
        items = json.loads(blob)["directory"]["item"] if blob else []
        ex = sorted([(it["name"], int(it.get("size") or 0)) for it in items
                     if re.search(r"ex[-_]?99|99[-_.]?[2-9]|presentation|slides|supplement", it["name"], re.I)
                     and it["name"].lower().endswith((".htm", ".html", ".pdf"))], key=lambda t: -t[1])
        if len(ex) < 2:
            return ""
        out = []
        for name, _sz in ex[1:3]:                               # 가장 큰 것(보도자료)은 이미 읽었다
            raw = lu.sec_get(lu.DOC.format(cik=cik, acc=acc, name=name), timeout=25)
            if not raw:
                continue
            t = brief.hk_text(raw) if name.lower().endswith(".pdf") else brief.plain(raw.decode("utf-8", "replace"))
            i = max(t.lower().find("segment"), 0)
            out.append(f"\n\n[투자자 자료 {name}]\n" + t[max(0, i - 300):max(0, i - 300) + 7000])
        if out:
            log("미국 IR 첨부", acc, len(out), "개")
        return "".join(out)
    except Exception as e:                                       # noqa: BLE001
        log("미국 IR 첨부 실패", acc, repr(e)[:120])
        return ""


# **8-K 첨부(보도자료)는 접수 직후 한동안 SEC 에 없다 — 없으면 다시 받는다(11/24).** 피드에 뜬 지 1분 안에 index.json 을 한 번
# 받아 보고 없으면 그대로 「숫자 대기」로 넘겼다. 11/23 장 마감 뒤 8-K 13건이 전부 「원문 0」이었고, 뉴스와이어가 안 잡힌 HPE·CENT 는
# Zacks 확인 기사가 뜰 때까지 76~87분 보류됐다(「77분 늦게 잡음」). 2분 남짓 다시 받아 보고, 그래도 없으면 예전처럼 숫자 대기로 간다.
# 기다리는 동안 POOL(8줄)을 붙잡지 않게 타이머로 다시 건다. 그 사이 보도자료로 먼저 나갔으면 맨 위 `_tg_already` 가 막는다.
EX99_WAITS = (10, 15, 20, 30, 45)


def us_process(cik, acc, name, upd, replay=False, _try=0, _wait=0):
    tick = cik_ticker().get(cik)
    if not tick:
        return
    code = tick.replace("-", ".")
    if H.skip("us", code, name):
        return
    pub_et = datetime.fromisoformat(upd).astimezone(ET).strftime("%Y-%m-%d %H:%M")
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"
    ev = base_event("us", code, name, pub_et, ET, "SEC 실적 공시(8-K·6-K) 보도자료", url)
    ev["replay"] = replay
    if not replay:
        # 보도자료를 먼저 잡았어도 **실제로 보냈을 때만** 접는다(12/24) — 기사에서 숫자를 못 읽어 보류 중인데도 숫자가 다 있는 8-K 를 버렸다.
        if _tg_already(ev):
            log(f"8-K {ev['key']} — 이미 보냄")
            return
        pid = PR_SENT.get((ev["key"], pub_et[:10]))
        pr = S.get(pid) if pid else None
        if pr and pr.get("tgWhy") and not pr["tgWhy"].startswith("이미 발표된"):
            log(f"8-K {ev['key']} — 보도자료 때 안 보내기로 함({pr['tgWhy']})")
            return
        if pid and not pr and _wait < 4:                         # 보도자료를 아직 처리하는 중 — 결과를 보고 정한다
            threading.Timer(30, POOL.submit, (safe, us_process, cik, acc, name, upd, replay, _try, _wait + 1)).start()
            return
    point = None
    raw = None
    try:
        raw = lu.ex99_html(cik, acc.replace("-", ""))
    except Exception as e:                                       # noqa: BLE001
        log("미국 첨부 받기 실패", code, repr(e)[:120])
        if "429" in str(e):
            _try = len(EX99_WAITS)                               # SEC 가 IP 를 잠갔다 — 더 두드리지 않는다
    if not raw and not replay and _try < len(EX99_WAITS):
        if _try == 0:
            log(f"8-K 첨부가 아직 없다 — 다시 받아 본다 {ev['key']}")
        threading.Timer(EX99_WAITS[_try], POOL.submit, (safe, us_process, cik, acc, name, upd, replay, _try + 1, _wait)).start()
        return
    if _try:
        log(f"8-K 첨부 {'받음' if raw else '끝내 못 받음'} {ev['key']} · 다시 받기 {_try}번")
    try:
        ev["_text"] = brief.us_text(raw)
        ev["_more"] = lambda: us_extra_text(cik, acc.replace("-", ""))   # IR 첨부는 요약 단계에서(앨범을 늦추지 않게)
        period = us_period(ev["key"], pub_et[:10])
        prior = lu.sec_prior(code, period)
        got = pr_table.read(raw, prior) if raw and prior else None
        if got and got.get("rev"):
            point = {"label": label_of(period), "rev": got["rev"], "opi": got.get("opi"),
                     "ni": got.get("ni"), "eps": got.get("eps")}
    except Exception:                                            # noqa: BLE001
        log("미국 표 읽기 실패", code, traceback.format_exc(limit=2))
    finish(ev, point)


def fpi_due(cik, upd):
    """**미국 상장 외국 기업은 8-K 대신 6-K 로 실적을 낸다**(11/03 그랩 GRAB — 텔레그램이 8-K Item 2.02 만 봐서 못 쐈다).
    6-K 는 실적 말고도 온갖 공시라 거른다: 우리 미국 캘린더에 접수일(동부) 앞뒤 하루 안의 실적 일정이 있는 회사만."""
    tick = cik_ticker().get(cik)
    if not tick:
        return False
    day = datetime.fromisoformat(upd.replace("Z", "+00:00")).astimezone(ET).date()
    r = H.row("us:" + tick.replace("-", "."), day.isoformat())
    try:
        return bool(r) and abs((date.fromisoformat(r[0]) - day).days) <= 1
    except (ValueError, TypeError):
        return False


def _feed_accs(xml):
    out = set()
    for e in ENTRY.findall(xml):
        a = re.search(r"AccNo:\s*</b>\s*([\d-]+)|AccNo:\s*([\d-]+)", html.unescape(e))
        if a:
            out.add(a.group(1) or a.group(2))
    return out


def us_watch():
    """SEC 「지금 막 올라온 공시」 목록(8-K·6-K)을 몇 초마다 본다.

    **목록이 끊기면 그 사이 공시를 영영 놓쳤다(12/05 회원님: "뒤늦게 쏘는 게 너무 많다").** 한 번에 40건만 받는데, SEC 가 시간 초과로
    몇 분씩 안 열리면(로그에 「미국 피드: The read operation timed out」이 몇 분마다) 실적 철 아침·장 마감 뒤에는 그 사이 40건이 넘게 올라와
    앞 것이 목록 밖으로 밀렸다 — 캘러리스 CAL·DSC 3시간, 데카르트 DSGX 10시간, 캐나디안 솔라 CSIQ 21시간을 다른 길(보도자료·빌드)로 늦게 찾았다.
    지금은 ① 받은 쪽에 이미 본 공시가 하나도 없으면 '구멍'으로 보고 다음 쪽(100건씩, 400건까지)을 이어 받아 본 데까지 메운다,
    ② 8-K·6-K 를 따로 받는다(8-K 가 시간 초과여도 6-K 는 본다), ③ 기다리는 시간을 15초 → 25초로."""
    seen = set()
    primed = {"8-K": False, "6-K": False}
    first = {"8-K": True, "6-K": True}                            # 켤 때 넓게 훑기가 남았나 — 세 쪽을 다 받으면 끝
    since = {}                                                    # 첫 쪽을 처음 받은 때 — 뒤쪽만 거듭 실패하면 거기서 10분까지
    while True:
        t0 = time.time()
        hit429 = failed = False
        if not cik_ticker():                                     # 회사 표가 없으면 공시를 봐도 어느 종목인지 몰라 그냥 버려진다 — 받을 때까지 안 본다(12/24)
            time.sleep(30)
            continue
        for form in ("8-K", "6-K"):
            wide = first[form]
            try:
                pages = []
                if wide:
                    # 켤 때는 앞 몇 쪽을 넘겨 본다 — 꺼져 있던 사이 올라온 공시가 최신 40건 밖으로 밀렸을 수 있다.
                    # 첫 요청이 실패해도 '훑었다'고 쳐서 그 공시들을 영영 놓쳤다(12/24) — 다 받을 때까지 다음 바퀴에 다시 훑는다.
                    try:
                        for st in range(0, 300, 100):
                            pages.append(http_get(FEED.format(form=form).replace("start=0&count=40", f"start={st}&count=100"), timeout=25))
                        first[form] = False
                    except Exception as e:                       # noqa: BLE001
                        if not pages:
                            raise
                        first[form] = time.time() - since.setdefault(form, time.time()) < 600
                        hit429 = hit429 or "429" in str(e)
                        log(f"미국 피드 {form}: 켤 때 훑기 {len(pages)}쪽까지만 받음 — 다시 훑는다", repr(e)[:80])
                else:
                    x = http_get(FEED.format(form=form), timeout=25)
                    pages.append(x)
                    st = 40
                    # 구멍 메우기 — 이 쪽에 이미 본 공시가 없으면 그 사이 40건 넘게 올라온 것이다
                    while primed[form] and _feed_accs(x) and not (_feed_accs(x) & seen) and st < 400:
                        x = http_get(FEED.format(form=form).replace("start=0&count=40", f"start={st}&count=100"), timeout=25)
                        pages.append(x)
                        st += 100
                    if st > 40:
                        log(f"미국 피드 {form}: 끊긴 사이를 메움 — {st}건까지 다시 봄")
                primed[form] = True
            except Exception as e:                               # noqa: BLE001
                log(f"미국 피드 {form}:", e)
                failed = True
                hit429 = hit429 or "429" in str(e)
                continue
            for xml in pages:
                for e in ENTRY.findall(xml):
                    acc = re.search(r"AccNo:\s*</b>\s*([\d-]+)|AccNo:\s*([\d-]+)", html.unescape(e))
                    acc = acc and (acc.group(1) or acc.group(2))
                    if not acc or acc in seen:
                        continue
                    seen.add(acc)
                    summ = html.unescape(e)
                    m = re.search(r"<title>[^<]*?-\s*(.*?)\s*\((\d{10})\)", e)
                    upd = re.search(r"<updated>([^<]+)</updated>", e)
                    if not (m and upd):
                        continue
                    if form == "8-K" and "2.02" not in summ:
                        continue
                    if form == "6-K" and not fpi_due(int(m.group(2)), upd.group(1)):
                        continue                                 # 외국 기업 6-K 는 실적 일정이 가까운 회사만(그랩 11/03)
                    if wide and stale(datetime.fromisoformat(upd.group(1).replace("Z", "+00:00"))):
                        continue                                 # 켤 때만 — 구멍 메우기로 찾은 것은 늦어도 보낸다(회원님 11/04)
                    POOL.submit(safe, us_process, int(m.group(2)), acc, html.unescape(m.group(1)), upd.group(1))
        if hit429:
            # 429 면 SEC 가 IP 를 잠근 것이다 — 두드릴수록 길어진다. 1분 쉰다(그 사이 것은 다음 바퀴의 구멍 메우기가 줍는다).
            time.sleep(60)
        elif failed:
            time.sleep(5)
        time.sleep(max(0.2, pace(US_EVERY, "us") - (time.time() - t0)))


# ── 미국 보도자료(뉴스와이어) — 8-K 보다 먼저 ─────────────────────────────
# 회원님(11/02): "에스티로더 실적 나왔는데 왜 안 잡았냐." 보도자료는 20:00(KST)에 나왔는데 8-K 는 40분 넘게 SEC 에 없었다 —
# 우리는 8-K(Item 2.02)만 보고 있었다. 뉴스와이어 실적 피드에서 **오늘·어제 캘린더에 있는 미국 회사**의 실적 제목을 잡아
# 같은 길(pr_table · finish)로 보낸다. 나중에 8-K 가 오면 같은 사건으로 보고 다시 보내지 않는다(PR_SENT).
PR_FEEDS = ["https://www.prnewswire.com/rss/financial-services-latest-news/earnings-list.rss",
            # GlobeNewswire 실적 주제 피드(그랩·외국 기업이 많이 쓴다) — 러너에서는 403 이었지만 Railway 에서는 열릴 수 있다(실패는 30분에 한 번만 적는다)
            "https://www.globenewswire.com/RssFeed/subjectcode/13-Earnings%20Releases%20And%20Operating%20Results/feedTitle/GlobeNewswire%20-%20Earnings%20Releases%20And%20Operating%20Results"]
# 야후 파이낸스 종목 뉴스 피드 — 오늘 발표 예정 종목 마흔 개씩 한 요청. 비즈니스와이어·GlobeNewswire·PR Newswire·회사 자체 발표가
# 한데 모여 오므로 어느 와이어로 냈든 잡힌다(회원님 11/03: "공시 아니어도 뉴스로라도 실시간으로").
YAHOO_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={syms}&region=US&lang=en-US"
PR_EVERY = float(os.environ.get("PR_EVERY", "15"))
PR_SENT = {}                                     # (열쇠, 현지 날짜) -> 사건 id. 실적이 아니라고 보고 버렸으면 "" (다른 기사는 막고 8-K 는 안 막는다)
PR_TITLE = re.compile(r"(report|announce|post|deliver|declare)s?\b.*\b(results|earnings)|\bresults\b.*\b(quarter|fiscal|year)|"
                      r"\b(first|second|third|fourth)[- ]quarter\b.*\b(results|earnings)|\bQ[1-4]\b.*\bresults", re.I)
YAHOO_DONE = re.compile(r"earnings snapshot|^(?=.*\b(reports?|posts?|surpass(es)?|tops?|beats?|lags?|miss(es)?|meets?|matches|delivers?)\b)"
                        r"(?=.*\b(Q[1-4]|quarter|quarterly)\b)(?=.*\b(earnings|results|loss|profit|revenues?)\b)", re.I)
PR_PREVIEW = re.compile(r"gears up|what to expect|ahead of|to report|will report|preview|set to|expected to|could|should|\?|"
                        r"exchange offer|tender offer|expiration|\bnotes\b", re.I)
PR_NOT = re.compile(r"gears up|what to expect|preview|ahead of|to report|will report|set to|expected to|estimates?\b|should you|"
                    r"\bbeat|\bmiss|analyst|transcript|\bstock\b|\bshares\b|investors|watch|\bvs\.?\b|key metrics|"
                    r"wall street|\bwhy\b|\bhow\b|\?|conference call|webcast|to announce|will announce|date|schedule|"
                    r"exchange offer|tender offer|expiration|\bnotes\b|dividend|redemption|pricing|consent solicitation|trial|study|phase", re.I)
PR_GUIDE = re.compile(r"\b(guidance|outlook|preliminary|pre-announce|business update|mid-quarter)\b", re.I)
PR_RESULT = re.compile(r"\b(results|reports?|reported|posts?)\b", re.I)
_PR_STOP = re.compile(r"\b(the|inc|incorporated|corp|corporation|co|company|companies|holdings?|group|ltd|limited|plc|n\.?v|s\.?a|"
                      r"class [a-c]|common stock|ordinary shares|ads|american depositary shares?)\b\.?", re.I)


def _pr_norm(s):
    s = html.unescape(s or "").replace("’", "'").replace("é", "e").replace("É", "E")
    s = _PR_STOP.sub(" ", s)
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


_PR_CAND = [None, []]


def pr_candidates():
    """오늘·어제·내일(동부) 캘린더의 미국 회사 -> [(정규화한 이름, 열쇠, 코드, 원문 이름)]."""
    today = datetime.now(ET).date()
    if _PR_CAND[0] == (H.ts, today):                             # 15초마다 부른다 — 이력을 새로 받거나 날이 바뀌었을 때만 다시 훑는다
        return _PR_CAND[1]
    ts, out = H.ts, []
    with H.lock:
        for key, rs in H.rows_by_key.items():
            if not key.startswith("us:"):
                continue
            r = min(rs, key=lambda r: abs((date.fromisoformat(r[0]) - today).days))
            # 시총 200억 달러 이상은 날짜와 상관없이 늘 본다 — 캘린더에 앞날이 없는 외국 기업(페라리 RACE: 나스닥 캘린더에 없고
            # 6-K 로만 지나간 발표가 잡힌다)도 보도자료가 나오는 그 순간 잡히게(회원님 11/03).
            big = max((x[11] or 0) for x in rs) >= 20
            if abs((date.fromisoformat(r[0]) - today).days) > 1 and not big:
                continue
            nm = _pr_norm(r[7] if len(r) > 7 else "")
            if len(nm) >= 4:
                out.append((nm, key, key[3:], r[7]))
    _PR_CAND[:] = [(ts, today), out]
    return out


def pr_watch():
    seen, warned, rot = set(), [0.0], [0]
    while True:
        t0 = time.time()
        try:
            cands = pr_candidates()
            syms = sorted({c[2].replace(".", "-") for c in cands})
            yf = [YAHOO_RSS.format(syms=",".join(syms[i:i + 40])) for i in range(0, len(syms), 40)]
            # 한 바퀴(15초)에 네 묶음씩 돌아가며 — 종목마다 1분에 한 번꼴, 야후를 1분에 열여섯 번만 두드린다
            rot[0] = (rot[0] + 4) % max(1, len(yf))
            feeds = PR_FEEDS + (yf + yf)[rot[0]:rot[0] + min(4, len(yf))]
            for feed in feeds:
                try:
                    xml = http_get(feed, ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0", timeout=20)
                except Exception as e:                           # noqa: BLE001
                    if time.time() - warned[0] > 1800:
                        log("보도자료 피드 실패", feed[:60], repr(e)[:100])
                        warned[0] = time.time()
                    continue
                for it in re.findall(r"<item>(.*?)</item>", xml, re.S):
                    title = html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1])).strip()
                    link = html.unescape((re.search(r"<link>(.*?)</link>", it, re.S) or [None, ""])[1]).strip()
                    pub = (re.search(r"<pubDate>(.*?)</pubDate>", it, re.S) or [None, ""])[1].strip()
                    if not link or link in seen:
                        continue
                    seen.add(link)
                    nt = " " + _pr_norm(title) + " "
                    # 회사 이름이 **제목 맨 앞**에 와야 한다 — 「Recursion's Q3 Earnings Beat … on Sanofi Milestone」을 사노피 발표로,
                    # 「D.A. Davidson … Delivers His Apple Earnings Takeaways」를 애플 발표로 잡았다(11/03). 보도자료·AP 는 이름이 앞에 온다.
                    hit = [c for c in cands if nt.startswith(" " + c[0] + " ")]
                    # 발표 **뒤에** 붙는 확인 기사 — AP 「Ferrari: Q3 Earnings Snapshot」 · Zacks 「Ferrari (RACE) Surpasses Q3 Earnings…」.
                    # 회사 보도자료 제목에 이름도 '실적'도 없을 때(페라리 11/03 「STRONG MIX … SUSTAIN Q3 GROWTH」) 이것으로 잡는다.
                    tick = re.findall(r"\((?:NYSE|NASDAQ|Nasdaq|NYSEAMERICAN)?:?\s*([A-Z][A-Z.\-]{0,6})\)", title)
                    if tick:
                        hit = [c for c in cands if c[2] in tick or c[2].replace(".", "-") in tick] or hit
                    done_note = bool(YAHOO_DONE.search(title)) and bool(hit) and not PR_PREVIEW.search(title)
                    if not done_note and (not PR_TITLE.search(title) or PR_NOT.search(title)):
                        continue                                 # 예고·분석 기사(「Gears Up to Report Q3 Earnings: What to Expect」)는 발표가 아니다
                    if PR_GUIDE.search(title) and not PR_RESULT.search(title):
                        continue                                 # 가이던스·전망만 낸 보도자료(12/16 스틸다이내믹스 「Provides Fourth Quarter … Earnings Guidance」)는 실적이 아니다
                    if len(hit) != 1:                            # 못 찾거나 둘 이상이면 안 보낸다(엉뚱한 회사보다 8-K 를 기다리는 게 낫다)
                        continue
                    try:
                        pt = parsedate_to_datetime(pub).astimezone(timezone.utc)
                    except (TypeError, ValueError):
                        pt = datetime.now(timezone.utc)
                    if stale(pt) or (datetime.now(timezone.utc) - pt).total_seconds() > 12 * 3600:
                        continue                                 # 야후 종목 피드에는 몇 주 전 기사도 섞여 온다 — 12시간 안의 것만
                    POOL.submit(safe, pr_process, hit[0], title, link, pt)
        except Exception as e:                                   # noqa: BLE001
            log("보도자료 감시:", repr(e)[:160])
        time.sleep(max(1.0, pace(PR_EVERY, "us") - (time.time() - t0)))


_ZK = re.compile(r"revenues? of \$\s?([\d,.]+)\s*(billion|million)[^.]{0,80}?quarter ended (\w+) (\d{4})[^$]{0,300}?"
                 r"year-ago revenues? of \$\s?([\d,.]+)\s*(billion|million)", re.I)


def zacks_point(key, period, raw):
    """확인 기사 본문의 「revenues of $1.98 billion for the quarter ended September 2026 … year-ago revenues of $1.71 billion」.
    **전년 값이 우리가 가진 전년 같은 분기와 2% 안일 때만** 이번 값을 쓴다(숫자를 다시는 틀리지 않게 — 11/03 회원님)."""
    t = re.sub(r"<[^>]+>", " ", raw)
    t = re.sub(r"\s+", " ", html.unescape(t))
    m = _ZK.search(t)
    if not m:
        return None
    k = lambda v, u: float(v.replace(",", "")) * (1e9 if u.lower() == "billion" else 1e6)
    cur, prev = k(m.group(1), m.group(2)), k(m.group(5), m.group(6))
    lab = label_of(period)
    py = _prev_year(lab)
    with H.lock:
        pts = [list(p) for p in (H.D.get("fin", {}).get(key) or {}).get("points") or []]
    ref = next((p[1] for p in pts if p[0] == py and p[1]), None)
    if not ref or abs(prev - ref) / ref > 0.02:
        log("확인 기사 숫자 — 전년 값이 우리 것과 안 맞아 버림", key, prev, ref)
        return None
    log("확인 기사에서 이번 분기 매출", key, lab, cur)
    return {"label": lab, "rev": cur}


def pr_process(c, title, link, pt):
    _nm, key, code, orig = c
    if H.skip("us", code, orig):
        return
    pub_et = pt.astimezone(ET).strftime("%Y-%m-%d %H:%M")
    if (key, pub_et[:10]) in PR_SENT:
        return
    # 발표 전 기사를 발표로 잡지 않는다(11/18 엔비디아: 11/16·11/17 아침 기사로 월·화에 가짜 발표가 떴다).
    # 캘린더 예정일이 나흘 안에 있으면 — 그보다 이른 날, 또는 장후 회사인데 그날 15:55 ET 전 기사는 버린다.
    with H.lock:
        r = H.row(key, pub_et[:10])
    if r:
        gap = (date.fromisoformat(r[0]) - date.fromisoformat(pub_et[:10])).days
        if 0 < gap <= 4 or (gap == 0 and r[10] == "장후" and pub_et[11:] < "15:55"):
            log(f"발표 전 기사라 건너뜀 {key} 예정 {r[0]} {r[10]} · 기사 {pub_et} {title[:60]}")
            return
    ev = base_event("us", code, orig, pub_et, ET, "보도자료(뉴스와이어)", link, title)
    PR_SENT[(key, pub_et[:10])] = ev["id"]
    point = None
    try:
        raw = http_get(link, ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0", timeout=25)
        ev["_text"] = brief.us_text(raw)
        period = us_period(key, pub_et[:10])
        prior = lu.sec_prior(code, period)
        got = pr_table.read(raw, prior) if raw and prior else None
        if got and got.get("rev"):
            point = {"label": label_of(period), "rev": got["rev"], "opi": got.get("opi"),
                     "ni": got.get("ni"), "eps": got.get("eps")}
        elif raw:
            point = zacks_point(key, period, raw)
    except Exception:                                            # noqa: BLE001
        log("보도자료 표 읽기 실패", code, traceback.format_exc(limit=2))
    log(f"보도자료로 먼저 잡음 {key} {title[:80]}")
    finish(ev, point)
    if not S.get(ev["id"]):
        PR_SENT[(key, pub_et[:10])] = ""


# ── 일본 ────────────────────────────────────────────────────────────────
def jp_seg_text(blob):
    """결산단신 첨부에서 セグメント情報 절의 글(표 포함)만 — AI 가 사업부 표를 읽게."""
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return ""
    best = ""
    for n in z.namelist():
        if "Attachment" not in n or not n.lower().endswith(".htm"):
            continue
        t = brief.plain(z.read(n).decode("utf-8", "replace"))
        i = t.find("報告セグメントごとの売上")
        if i < 0:
            i = t.find("セグメント情報")
        if i >= 0 and len(t) - i > len(best):
            best = t[i:i + 6000]
    return best


IR_TITLE = re.compile(r"説明資料|説明会資料|補足資料|プレゼンテーション|決算概要|Presentation|ハイライト")


def jp_ir_text(code, day, tries=3):
    """설명자료가 결산단신보다 몇십 초 늦게 올라오는 회사가 있다 — 30초 간격으로 세 번까지 본다.
    (요약은 그림 앨범을 보낸 뒤에 붙으므로 기다려도 알림이 늦지 않는다.)"""
    for n in range(tries):
        t = _jp_ir_text(code, day)
        if t or n == tries - 1:
            return t
        time.sleep(30)
    return ""


def _jp_ir_text(code, day):
    """같은 날 TDnet 에 올라온 그 회사의 결산 설명자료(IR PDF) 글 — 분기 사업부 표가 대개 여기 있다.
    회원님(10/30): "IR 자료랑 IR 홈페이지 같은 것도 활용하면 되잖아." """
    try:
        rows = []
        for page in (1, 2, 3, 4):
            txt = fj.get(fj.LIST_URL.format(page=page, day=day.replace("-", "")))
            if not txt:
                break
            for m in fj.ROW_RE.finditer(txt):
                d = m.groupdict()
                if d["code"].strip()[:4] == code:
                    rows.append(d)
        for d in rows:
            title = fj.TAGS.sub("", d["titlecell"]).strip()
            link = fj.LINK_RE.search(d["titlecell"] or "")
            if not link or not IR_TITLE.search(title) or not link.group(1).lower().endswith(".pdf"):
                continue
            pdf = fj.get("https://www.release.tdnet.info/inbs/" + link.group(1), binary=True)
            t = brief.hk_text(pdf) if pdf else ""
            i = t.find("セグメント")
            log("일본 IR 자료", code, title[:40], len(t))
            return t[:20000]                            # 추이 표가 여러 쪽에 흩어져 있다 — 앞 20,000자 통째로
    except Exception as e:                                       # noqa: BLE001
        log("일본 IR 자료 실패", code, repr(e)[:120])
    return ""


def jp_seg_now(key, blob, now, seg):
    """결산단신 XBRL 의 부문 누계 + 지난 누계(segments_jp.json raw) -> 이번 분기 단독 부문 값을 **AI 없이** 곧바로.
    이름은 전년 같은 분기 값이 사이트 막대와 원 단위까지 같은 것끼리 짝짓는다(그래서 표기가 달라도 안전하다).
    회원님(10/30): "실적 방금 쏴준 거 또 3분기 거 안 가져왔잖아." — 알림 그림에 이번 분기 사업부가 들어가게."""
    if not seg or not seg.get("pts"):
        return None
    try:
        raw = H.group("SEGRAW").get(key) or {}                   # segments_jp.json 의 raw(pack.FILE_GROUPS)
    except ValueError:
        raw = {}
    pts = {}
    for span, row in raw.items():
        st, _, en = span.partition("/")
        if st and en:
            pts[(st, en)] = fj.seg_clean(row)
    for st, en, row in fj.read_segments(blob):
        pts[(st, en)] = fj.seg_clean(row)
    pts = {k: r for k, r in pts.items() if len(r) >= 2}
    q = fj.seg_quarters([(st, en, r) for (st, en), r in pts.items()])
    if not q:
        return None
    label, end = now["label"], max(q)
    cur = q[end]
    # **이번 분기 석 달 치일 때만**(12/24) — 아래 셋이 모두 이번 분기 값인 척 그림에 실렸다. ① 부문 표가 없는 단신이면 max(q) 는 지난 분기다.
    # ② 앞 누계 하나가 빠졌으면 두 분기 합이다(세키스이하우스 3분기 단독주택 1,077억 엔 → 2,477억 엔). ③ 회사가 부문 이름을 여럿 바꾸면
    # 앞 누계를 못 빼 누계가 그대로 남는다(닛산 3분기 합이 총매출의 1.95배) — 새 이름이 있고 합이 총매출을 15% 넘게 웃돌면 안 쓴다.
    ok = False
    for st in [s for s, e in pts if e == end] if end == now["end"] else []:
        past = max([e for s, e in pts if s == st and e < end], default="")
        new, gone = (set(pts[(st, end)]) - set(pts[(st, past)]), set(pts[(st, past)]) - set(pts[(st, end)])) if past else ((), ())
        ok = ok or ((date.fromisoformat(end) - date.fromisoformat(past or st)).days <= 125
                    and (not new or len(new) == len(gone) == 1 or sum(cur.values()) <= now["rev"] * 1.15))
    if not ok:
        log("XBRL 부문이 이번 분기 석 달 치가 아님", key, label, end)
        return None
    rows = {p[0]: p for p in seg["pts"]}
    names = seg["names"]
    out = {}
    # 짝짓기 ① 같은 분기 값이 사이트 막대와 원 단위까지 같은 것 — 전년 같은 분기만 보던 시절에는 그 분기가
    # 사이트에서 비면(일본은 2024년부터 3·4분기 이력이 빈다) 통째로 못 맞췄다(9830, 10/30). 겹치는 분기 전부를 본다.
    # 분기 이름은 사이트와 같은 규칙(q_label_end)으로 — 끝난 달로 매기면 1·4·7·10월에 끝나는 회사가 한 칸 밀려 68곳 중 5곳만 맞았다(12/24)
    for e, row in q.items():
        site = rows.get(q_label_end(e)) if e != end else None
        if not site:
            continue
        for n, v in row.items():
            for i, sn in enumerate(names):
                sv = site[i + 1]
                if sn not in out and n in cur and sv and v is not None and abs(v - sv) <= max(1, abs(sv) * 0.005):
                    out[sn] = cur[n]
    # ② 이름이 글자 그대로 같은 것(공백·전각만 무시)
    norm = lambda x: re.sub(r"\s|　", "", str(x))           # noqa: E731
    for n, v in cur.items():
        for sn in names:
            if sn not in out and norm(n) == norm(sn):
                out[sn] = v
    now = [n for i, n in enumerate(names) if rows[seg["pts"][-1][0]][i + 1] is not None]
    if len(out) < max(2, len(now) - 0):
        log("XBRL 부문 짝 못 맞춤", key, list(cur)[:5], names[:5])
        return None
    log("XBRL 부문 이번 분기", key, label, len(out), "개")
    return {"label": label, "names": names, "vals": [out.get(n) for n in names]}


NOG_PATH = DATA / "noguide.json"
try:
    NOG = json.loads(NOG_PATH.read_text())
except (OSError, ValueError):
    NOG = {}


def mark_noguide(code, vals, got):
    """원문을 다 찾아봐도 연간 예상이 없는 회사 — 'none'(예상 자체를 안 냄)·'quarter'(다음 분기 예상만). 찾으면 지운다."""
    if got:
        if NOG.pop(code, None):
            put_file(NOG_PATH, json.dumps(NOG))
        return
    if not vals:
        return
    fc = [cid for n in fj.NAME_REV + fj.NAME_OPI for cid, _, _ in vals.get(n, []) if fj.FORECAST_CTX.search(cid)]
    kind = "quarter" if any(re.search(r"Quarter|AccumulatedQ|Q[1-4]", c) for c in fc) else "none"
    if NOG.get(code) != kind:
        NOG[code] = kind
        put_file(NOG_PATH, json.dumps(NOG))


def noguide_text(code):
    k = NOG.get(code)
    return {"none": "연간 실적 전망을 내지 않는 회사", "quarter": "연간 전망 없이 다음 분기 전망만 내는 회사"}.get(k, "")


GQ_LAST = {}


def guide_q_from(code, vals, day, quiet=False):
    """결산단신 XBRL 의 누계 예상(연간 아님) -> GQ 에 적고 다음 분기 단독 예상을 돌려준다."""
    recs = fj.forecasts_from(vals)
    fcs = [r for r in recs if not r.get("base") and r["kind"] in ("Q1", "H1", "Q3")]
    if not fcs:
        return None
    fc = max(fcs, key=lambda r: r["end"])
    base = max((r for r in recs if r.get("base") and r["start"] == fc["start"] and r["end"] < fc["end"]),
               key=lambda r: r["end"], default=None)
    out = GQ.add(code, fc, base, day)
    if out and not quiet:
        log("분기 가이던스", code, out["label"], out["span"], "매출", out.get("rev"), "영업이익", out.get("opi"))
    return out


def guide_q_compare(ev):
    """다음 분기 단독 예상을 이번 분기 실적(QoQ)·전년 같은 분기(YoY)와 견준다."""
    q = ev.get("guideQ")
    if not q:
        return
    with H.lock:
        pts = {p[0]: p for p in ((H.D.get("fin", {}).get(ev["key"]) or {}).get("points") or [])}
    cur = ev.get("point")
    if cur and cur[1] and q.get("rev") and q["span"] == "분기":
        q["qoq"] = (q["rev"] / cur[1] - 1) * 100
        if cur[2] and q.get("opi") is not None and cur[2] > 0:
            q["qoqOpi"] = (q["opi"] / cur[2] - 1) * 100
    py = pts.get(prev_year(q["label"]))
    if py and py[1] and q.get("rev"):
        q["yoy"] = (q["rev"] / py[1] - 1) * 100
    q["fyq"] = fyq_label(ev["code"], q["end"])


def guide_q_line(ev):
    q = ev.get("guideQ")
    if not q or q.get("rev") is None:
        return ""
    parts = [f"매출 {fmt_jpy(q['rev'])}" + (f" (QoQ {pct(q['qoq'])}" + (f" / YoY {pct(q['yoy'])}" if q.get("yoy") is not None else "") + ")"
                                            if q.get("qoq") is not None else "")]
    if q.get("opi") is not None:
        parts.append(f"영업이익 {fmt_jpy(q['opi'])}" + (f" (QoQ {pct(q['qoqOpi'])})" if q.get("qoqOpi") is not None else ""))
    head = f"다음 {q['span']}({q['label']}" + (f"·{q['fyq']}" if q.get("fyq") else "") + ")"
    return f"🗓 {html.escape(head)} 가이던스 : " + html.escape(" / ".join(parts))


def cum_actual(code, start, end):
    """사이트 분기 실적을 더해 누계(start~end)를 만든다 — PDF·IR 에서 읽은 누계 예상에서 뺄 밑절미."""
    with H.lock:
        pts = ((H.D.get("fin", {}).get(f"jp:{code}") or {}).get("points") or [])
    tot = [0.0, 0.0, None]
    n = 0
    for p in pts:
        m = re.match(r"(\d)Q(\d\d)", p[0] or "")
        if not m:
            continue
        ym = f"20{m.group(2)}-{int(m.group(1)) * 3:02d}"
        if start[:7] <= ym <= end[:7]:
            tot[0] += p[1] or 0
            tot[1] += p[2] or 0
            n += 1
    return {"rev": tot[0], "opi": tot[1], "ni": None, "end": end} if n else None


def guide_from_pdf(code, name, url, day, vals=None):
    """결산단신 PDF 첫 두 쪽 -> 연간 예상 -> 가이던스 변천에 적는다. 직전 예상의 절반~두 배 밖이면 안 쓴다(단위 오독)."""
    try:
        text = brief.pdf_text(http_get(url, ua=BROWSER_UA, timeout=30, binary=True), 2)
    except Exception as e:                                       # noqa: BLE001
        log("결산단신 PDF 실패", code, repr(e)[:100])
        return None
    g = brief.fy_from_text(name, text)
    if g and g.get("cum_end") and g.get("rev"):             # 연간 없이 누계 예상만 적힌 결산단신 — 분기 가이던스로
        start = f"{int(g['cum_end'][:4]) - (1 if int(g['cum_end'][5:7]) - g.get('cum_months', 9) + 1 <= 0 else 0)}-" \
                f"{(int(g['cum_end'][5:7]) - g.get('cum_months', 9)) % 12 + 1:02d}-01"
        base = None
        if vals:
            bs = [r for r in fj.forecasts_from(vals) if r.get("base") and r["end"][:7] < g["cum_end"]]
            base = max(bs, key=lambda r: r["end"], default=None)
        base = base or cum_actual(code, start, f"{g['cum_end']}-28")
        rec = {"start": start, "end": g["cum_end"] + "-28", "rev": g.get("rev"), "opi": g.get("op"), "ni": g.get("eps"),
               "months": g.get("cum_months", 9), "kind": "Q3"}
        out = GQ.add(code, rec, base, day, src="pdf")
        if out:
            GQ_LAST[code] = out
            log("분기 가이던스 AI 판독", code, out["label"], out["span"])
        return None
    if not g or not g.get("rev"):
        log("연간 예상 판독 없음", code, "글", len(text or ""), url.rsplit("/", 1)[-1])
        return None
    st = stage_of(g["fy_end"] + "-28", day)
    before = GD.get(code).get(g["fy_end"], {})
    prev = next((before[s] for s in reversed(STAGES[:STAGES.index(st)]) if s in before), None) if st else None
    if prev and prev[0] and not 0.5 <= g["rev"] / prev[0] <= 2:
        log("연간 예상 판독 버림(단위?)", code, g)
        return None
    out = GD.add(code, {"end": g["fy_end"] + "-28", "rev": g.get("rev"), "opi": g.get("op"), "ni": g.get("eps")}, day)
    log("연간 예상 AI 판독", code, g["fy_end"], st, "매출", g.get("rev"))
    return out


AUDIT_LOCK = threading.Lock()


def guide_audit(days=45, limit=600):
    if not AUDIT_LOCK.acquire(blocking=False):
        log("가이던스 점검 — 이미 도는 중")
        return
    try:
        _guide_audit(days, limit)
    finally:
        AUDIT_LOCK.release()


GA_SEEN = {}                                                     # (코드, 발표일) -> 마지막으로 점검한 때


def _guide_audit(days=45, limit=600):
    """매일 — 최근 실적을 낸 일본 회사 중 그 분기 가이던스가 빈 곳을 원본(JPX 보관소 결산단신)으로 메운다.
    XBRL 이 먼저, 안 되면 PDF 첫 쪽을 AI 가 읽는다. 회원님(10/30): 일본 가이던스는 반드시 차트에."""
    today = datetime.now(JST).date()
    with H.lock:
        rows = [(k, rs) for k, rs in H.rows_by_key.items() if k.startswith("jp:")]
    todo = []
    for k, rs in rows:
        for r in rs:
            try:
                d = date.fromisoformat(r[0])
            except ValueError:
                continue
            m = re.match(r"(\d+)월", r[3] or "")
            if not m or not (today - timedelta(days=days) <= d <= today):
                continue
            fm = int(m.group(1))
            # 그 결산단신이 싣는 연간 예상 = 발표일 다음에 오는 결산월(분기면 이번 회계연도, 본결산이면 다음 회계연도)
            fy = f"{d.year if d.month < fm else d.year + 1}-{fm:02d}"
            st = stage_of(fy + "-28", r[0])
            AUDIT_ROWS[k[3:]] = (r[0], r[2] or r[7], max((x[11] or 0) for x in rs), fy, st)
            if st and st not in GD.get(k[3:]).get(fy, {}) and not any(v.get("pub") == r[0] for v in GQ.get(k[3:]).values()):
                todo.append((k[3:], r[0], r[2] or r[7], max((x[11] or 0) for x in rs)))
            break
    todo = sorted(set(todo), key=lambda t: -t[3])[:limit]
    todo = [t for t in todo if NOG.get(t[0]) != "none" or t[1] >= (datetime.now(JST) - timedelta(days=3)).strftime("%Y-%m-%d")]
    # 같은 곳을 2시간마다 다시 받아 봤다(11/28 로그: 78곳 → 0곳 메움, 날마다 되풀이). 못 채운 곳은 20시간 쉰다.
    now_ = time.time()
    todo = [t for t in todo if now_ - GA_SEEN.get((t[0], t[1]), 0) > 20 * 3600]
    for t in todo:
        GA_SEEN[(t[0], t[1])] = now_
    log("가이던스 빈칸 점검", len(todo), "곳")
    got = 0
    for code, day, name, cap in todo:
        lastvals = None                                  # XBRL 이 없는 공시면 아래에서 정의 전에 읽혀 NameError 였다(11/22)
        try:
            with _yano["lock"]:
                time.sleep(0.4)
            j = json.loads(http_get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=30", ua=BROWSER_UA, timeout=30))
            items = [it.get("Tdnet", it) for it in j.get("items") or []]
            hit = next((it for it in items if (it.get("pubdate") or "")[:10] == day and fj.TANSHIN.search(it.get("title") or "")
                        and not fj.NOT_TANSHIN.search(it.get("title") or "")), None)
            if not hit:
                continue
            res = None
            if hit.get("url_xbrl"):
                fn = hit["url_xbrl"].rsplit("/", 1)[-1]
                for base in ("https://www.release.tdnet.info/inbs/", f"https://www2.jpx.co.jp/disc/{code}0/"):
                    try:
                        vals = fj.read_summary(http_get(base + fn, ua=BROWSER_UA, timeout=40, binary=True))
                    except Exception as e:                       # noqa: BLE001
                        log("결산단신 zip 실패", code, base[8:30], repr(e)[:80])
                        continue
                    fc = fj.forecast_from(vals or {})
                    res = GD.add(code, fc, day) or (guide_q_from(code, vals, day) if vals else None)
                    lastvals = vals
                    if not res:
                        ns = next((n for n in fj.NAME_REV if (vals or {}).get(n)), "")
                        log("XBRL 예상 못 씀", code, "항목", len(vals or {}), "예상", fc, "매출 문맥", ns,
                            [(c[:70], se) for c, _, se in (vals or {}).get(ns, [])][:5])
                    break
            # XBRL 에 예상 문맥이 하나도 없으면 PDF 에도 없다(같은 문서다) — AI 로 읽지 않고 '없음'으로 적는다.
            # 전에는 회사마다 PDF 세 벌 × AI 판독을 돌려 148곳에 몇 시간이 걸렸다(10/31).
            has_fc = any(fj.FORECAST_CTX.search(cid) for n in fj.NAME_REV + fj.NAME_OPI + fj.NAME_NI
                         for cid, _, _ in (lastvals or {}).get(n, []))
            if not res and has_fc and hit.get("document_url"):
                pn = hit["document_url"].rsplit("/", 1)[-1]
                # 셋째 경로: 야후파이낸스 재팬이 결산단신 PDF 를 그대로 보관한다(1401 접두를 뗀 번호, 10/31 확인)
                yurl = f"https://finance-frontend-pc-dist.west.edge.storage-yahoo.jp/disclosure/{day.replace('-', '')}/{pn[4:]}"
                for base in ("https://www.release.tdnet.info/inbs/" + pn, f"https://www2.jpx.co.jp/disc/{code}0/" + pn, yurl):
                    try:
                        http_get(base, ua=BROWSER_UA, timeout=20, binary=True)      # 받아지는 첫 경로에서 **한 번만** 읽는다
                    except Exception:                                # noqa: BLE001
                        continue
                    res = guide_from_pdf(code, name, base, day, lastvals) or GQ_LAST.pop(code, None)
                    break
            big = cap * 1e9 * float(H.D.get("usdKrw") or 1400) >= 1e12
            if not res and not has_fc and lastvals:
                mark_noguide(code, lastvals, None)
            if not res and big and day >= (datetime.now(JST) - timedelta(days=28)).strftime("%Y-%m-%d"):
                ir = jp_ir_text(code, day, tries=1)                 # 결산단신엔 없고 설명자료에만(르네사스형)
                nq = brief.next_q_from_text(name, ir) if ir else None
                if nq:
                    rec = {"start": "", "end": nq["end"] + "-28", "rev": nq.get("rev"), "opi": nq.get("op"), "ni": None, "months": 3, "kind": "Q1"}
                    res = GQ.add(code, rec, None, day, src="ir")
                    if res:
                        log("분기 가이던스(IR 자료)", code, res["label"], res.get("rev"))
            got += 1 if res else 0
            mark_noguide(code, locals().get("lastvals"), res)
            lastvals = None
        except Exception as e:                                   # noqa: BLE001
            log("가이던스 점검 실패", code, repr(e)[:100])
    log("가이던스 빈칸 점검 끝", got, "/", len(todo), "곳 메움")
    guide_report(todo, got)


AUDIT_ROWS = {}
REPORT = {}


def guide_report(todo, got):
    """점검 결과를 숫자로 — 회원님(10/31): "내가 짚어주기 전에." 하루 한 번 텔레그램으로, 언제든 /api/audit."""
    n = len(AUDIT_ROWS)
    still = [(c, d, nm, cap) for c, (d, nm, cap, fy, st) in AUDIT_ROWS.items()
             if st and st not in GD.get(c).get(fy, {}) and not any(v.get("pub") == d for v in GQ.get(c).values())]
    kinds = collections.Counter(NOG.get(c, "?") for c, *_ in still)
    unknown = sorted([(c, nm, cap) for c, d, nm, cap in still if c not in NOG], key=lambda x: -x[2])
    REPORT.update({"ts": now_iso(), "filers45d": n, "missing_before": len(todo), "filled": got, "missing_after": len(still),
                   "no_annual": kinds.get("none", 0), "quarter_only": kinds.get("quarter", 0), "unknown": [c for c, _, _ in unknown]})
    msg = (f"🧾 <b>일본 가이던스 점검</b> ({datetime.now(KST).strftime('%m/%d %H:%M')})\n"
           f"최근 45일 발표 {n}곳 · 기록 있음 {n - len(still)}곳 · 없음 {len(still)}곳\n"
           f"└ 연간 전망 안 냄 {kinds.get('none', 0)} · 분기 전망만 {kinds.get('quarter', 0)} · 미확인 {len(unknown)}"
           + (("\n미확인(시총순): " + ", ".join(f"{nm}({c})" for c, nm, _ in unknown[:15])) if unknown else ""))
    REPORT["text"] = msg
    today = datetime.now(KST).strftime("%Y-%m-%d")
    sent_path = DATA / "audit_sent.txt"
    try:
        REPORT.setdefault("sent", sent_path.read_text().strip())
    except OSError:
        pass
    # 텔레그램으로는 안 보낸다(회원님 11/01: "하지 마"). 숫자는 /api/audit 로만 본다.
    log("가이던스 점검 보고", REPORT["filers45d"], "곳 중 없음", REPORT["missing_after"], "미확인", len(unknown))


def jp_process(row, day, replay=False):
    code = row["code"]
    if H.skip("jp", code, row["name"]):
        return
    ev = base_event("jp", code, row["name"], f"{day} {row['time']}", JST, "TDnet 결산단신",
                    fj.LIST_URL.format(page=1, day=day.replace("-", "")), row["title"])
    ev["replay"] = replay
    point = blob = None
    try:
        zurl = "https://www.release.tdnet.info/inbs/" + row["zip"]
        blob = fj.get(zurl, binary=True)
        if blob:
            vals = fj.read_summary(blob)
            ev["_text"] = fj.read_narrative(blob) + "\n\n[세그먼트 정보]\n" + jp_seg_text(blob)
            ev["_more"] = lambda: "\n\n[결산 설명자료(IR)]\n" + jp_ir_text(code, day)
            if vals:
                ev["guide"] = GD.add(code, fj.forecast_from(vals), day)
                ev["guideQ"] = guide_q_from(code, vals, day)      # 연간 없이 다음 분기(누계) 예상만 내는 회사(키옥시아·디스코)
            if not ev.get("guide") and not ev.get("guideQ") and row.get("pdf"):   # XBRL 로 못 뽑았다 — 첫 쪽 표를 AI 가 읽는다
                ev["guide"] = guide_from_pdf(code, ev["name"], "https://www.release.tdnet.info/inbs/" + row["pdf"], day, vals)
                ev["guideQ"] = ev.get("guideQ") or GQ_LAST.pop(code, None)
            guide_told(ev)
            if ev.get("guideQ"):
                guide_q_compare(ev)
            mark_noguide(code, vals, ev.get("guide") or ev.get("guideQ"))
            prior = fj.base_series().get(f"jp:{code}", {})
            q = fj.quarter_from(vals, prior) if vals else None
            if vals and not q and not prior:                  # 이력 파일을 못 읽었다 — 잠깐 뒤 한 번 더
                time.sleep(3)
                prior = fj.base_series().get(f"jp:{code}", {})
                q = fj.quarter_from(vals, prior)
                log("일본 앞 분기 다시 읽음", code, "분기", len(prior), "→", "수치" if q else "수치 없음")
            if q:
                point = {"label": q["label"], "rev": q["rev"], "opi": q.get("opi"), "ni": q.get("ni")}
                with H.lock:
                    sg = H.D.get("seg", {}).get(f"jp:{code}")
                try:
                    sp = jp_seg_now(f"jp:{code}", blob, q, sg)
                    if sp:
                        ev["segPoint"] = sp           # 그림(사이트 화면)에 이번 분기 사업부가 바로 들어간다
                except Exception:                     # noqa: BLE001
                    log("XBRL 부문 실패", code, traceback.format_exc(limit=2))
            ev["url"] = zurl
    except Exception:                                            # noqa: BLE001
        log("일본 결산단신 실패", code, traceback.format_exc(limit=2))
    log("일본", code, "zip" if blob else "zip 없음", "수치" if point else "수치 없음", "설명", len(ev.get("_text") or ""))
    finish(ev, point)


# 결산단신보다 먼저 실적을 알리는 공시 — 다카라토미 10/29 「上期業績予想と実績値との差異」(결산단신은 11/10).
PRE_RE = re.compile(r"業績予想.{0,12}修正|予想.{0,6}実績.{0,6}差異|実績.{0,8}差異|決算速報|業績速報|業績.{0,4}(概要|概況)に関する")
# 예전에는 「…配当予想の修正に関するお知らせ」로 끝나면 배당만 바뀐 공시로 보고 버렸는데, 여기까지 온 것은 모두 「業績予想…修正」이 같이 있는
# 공시였다 — 233건 가운데 22건(스미토모베이크라이트 +33%·세키스이카세이힌…)이 통째로 빠졌다(12/24). 배당만 바뀐 것은 PRE_RE 에 안 걸린다.
PRE_SKIP = re.compile(r"決算短信|訂正|取消|中止|延期")
# 이미 다룬 월차 (코드, 달, 기준). 메모리에만 두니 서버를 다시 켤 때마다 그날 월차가 또 나갔다 — 볼륨에 남긴다(12/24).
MON_PATH = DATA / "mon_sent.json"
try:
    MON_SENT = {tuple(x) for x in json.loads(MON_PATH.read_text(encoding="utf-8"))}
except (OSError, ValueError, TypeError):
    MON_SENT = set()
MON_DONE = set(MON_SENT)                         # 볼륨에 적는 몫 — MON_SENT 는 지금 보내는 중인 것까지
MON_LOCK = threading.Lock()


def mon_new(key):
    """처음 보는 월차(종목, 달)면 True — 같은 달을 TDnet 과 사이트 두 길로 잡아도 한 번만."""
    with MON_LOCK:
        if key in MON_SENT:
            return False
        MON_SENT.add(key)
    return True


def mon_done(ev):
    """다 다룬 월차(보냈거나 안 보내기로 함)를 볼륨에. 보내다 꺼지거나 못 간 것은 안 적혀 있으니 켤 때 다시 줍는다."""
    with MON_LOCK:
        MON_DONE.add((ev["code"], ev["mon"]["period"]))
        put_file(MON_PATH, json.dumps(sorted(MON_DONE, key=lambda k: k[1])[-5000:], ensure_ascii=False))


REV_KO = (("rev", "매출"), ("opi", "영업이익"), ("ord", "경상이익"), ("tax", "세전이익"), ("ni", "순이익"))
TAN = {}                                         # {(날, 코드): 결산단신 사건 번호} — 같은 날 적시공시가 그 알림을 기다린다
REVX = set()                                     # {(날, 코드, 시각)} — XBRL 이 든 예상 수정 공시. 같은 분에 같이 낸 설명자료는 안 읽는다


def rev_use(recs, text):
    """수정 공시 XBRL 에서 쓸 칸 — 연결, 연결을 안 내는 회사는 개별. **개별 칸만 있는데 글에 「連結」이 나오면 안 쓴다**: 연결 예상은 글에만
    적고 XBRL 에는 개별만 넣는 회사가 있다(중국전력·요코레이 — 개별만 든 29곳 중 10곳, 12/24). 그때는 글을 AI 가 읽는다."""
    text = text if "予想" in re.sub(r"\s", "", text or "") else ""             # 글꼴이 깨져 읽힌 PDF 는 못 읽은 것이다(210건 중 5건)
    cons = [r for r in recs if r["cons"]]
    return cons or ([] if not text or re.search(r"(?<!非)連結", re.sub(r"\s", "", text)) else recs)


def rev_info(recs):
    """수정 공시 XBRL 칸 -> preInfo. 연간이 움직였으면 연간, 그대로면 움직인 상반기."""
    out = None
    for r in recs:
        rows = [dict({"n": n, "prev": r["prev"].get(k), "now": r["now"][k]}, **{s: r[s][k] for s in ("range", "was") if k in r[s]})
                for k, n in REV_KO if k in r["now"]]
        if not rows:
            continue
        y, m = int(r["end"][:4]), int(r["end"][5:7]) + 6           # 상반기 칸에는 결산기가 없다 — 끝난 달에서 여섯 달 뒤(시작한 달로 세면 11/20 결산인 조지루시가 10월기가 된다)
        fy = r["end"][:7] if r["kind"] == "FY" else f"{y + (m > 12)}-{(m - 1) % 12 + 1:02d}"
        info = {"what": "가이던스 수정", "period": f"{fy[:4]}년 {int(fy[5:])}월기 {'연간' if r['kind'] == 'FY' else '상반기'}", "rows": rows, "src": "xbrl"}
        if any(v and v[0] for v in map(rev_move, rows)):
            return info
        out = out or info
    return out


def jp_pre_process(row, day, replay=False, _try=0):
    def again(sec):
        w = threading.Timer(sec, POOL.submit, (safe, jp_pre_process, row, day, replay, _try + 1))
        w.daemon = True
        w.start()
    code, title = row["code"], row["title"]
    if H.skip("jp", code, row["name"]) or not replay and _tg_settled(S.get(f"jp:{code}:{day} {row['time']}/pre/{Path(row['pdf']).stem}")):
        return
    if not replay and (day, code) in TAN:                        # 같은 날 결산단신도 나왔다 — 그 알림에 새 예상이 같이 실린다
        t = S.get(TAN[(day, code)]) or {}
        if t.get("t_tg") and row["time"] <= t["time"]:           # 그보다 늦게 낸 수정은 읽어 보고 숫자가 다르면 보낸다(_tg_already)
            log("적시공시 — 결산단신 알림에 실렸다", code, title[:40])
            return
        if not t.get("t_tg") and not t.get("hold") and not t.get("tgWhy") and _try < 20:       # 아직 처리 중 — 30초마다, 10분까지. 결산이 안 나가면 이 공시를 보낸다
            return again(30)
    url = "https://www.release.tdnet.info/inbs/" + row["pdf"]
    ev = base_event("jp", code, row["name"], f"{day} {row['time']}", JST, "TDnet 적시공시", url, title)
    ev["replay"] = replay
    if not ev["sector"]:                                         # 결산을 낸 뒤 달력 줄에 업종이 비는 회사가 73곳 — 앞서 본 같은 회사 사건에서(4465 가 화학인데 지나갔다)
        with S.lock:
            ev["sector"] = next((e["sector"] for e in S.of(ev["key"]) if e.get("sector")), "")
    text, recs, lost = "", [], False
    try:
        text = brief.pdf_text(http_get(url, ua=BROWSER_UA, timeout=30, binary=True), 6)
    except Exception as e:                                       # noqa: BLE001
        lost = True
        log("적시공시 PDF 실패", code, repr(e)[:120])
    if row.get("zip") and REV_TITLE.search(title):               # 업적예상 수정 XBRL — 직전·새 예상이 칸으로 다 있다(AI 보다 빠르고 정확하다)
        try:
            recs = fj.revised_from(fj.read_summary(http_get("https://www.release.tdnet.info/inbs/" + row["zip"], ua=BROWSER_UA, timeout=30, binary=True)) or {})
        except Exception as e:                                   # noqa: BLE001
            log("업적예상 수정 XBRL 실패", code, repr(e)[:100])
    use = rev_use(recs, text)
    if recs and not use and re.search(r"個別業績予想.{0,3}修正", title) and "連結" not in title:
        log("개별 예상만 수정 — 회사 전체(연결) 가이던스가 아니다", code, title[:40])
        return
    p = rev_info(use) or brief.pre_read(ev["name"], title, text)
    if not p and (p is None or lost) and not replay and _try < 26:       # AI 가 답을 못 했거나(계정이 모두 한도로 쉼) 원문을 못 받았다 — 갈수록 띄엄띄엄 다시
        wait = max(brief.rest_left() + 60, 120 * (_try + 1))
        log("적시공시 못 읽음 — 다시", code, title[:40], f"{wait / 60:.0f}분 뒤")
        return again(wait)
    if not p:
        log("적시공시 숫자 없음", code, title[:40], "글", len(text))
        return
    if not REV_TITLE.search(title):                              # 「예상과 실적의 차이」는 실적이지 새 예상이 아니다 — AI 가 뭐라 하든 제목으로 가른다
        p["what"] = "실적 미리보기"
    elif "差異" not in title or "연간" in p["period"]:            # 막 끝난 기간의 예상을 고친 것(10월 말 상반기 상향…)도 예상 수정이다 — AI 는 '실적'이라 부르곤 한다
        p["what"] = "가이던스 수정"
    ev["preInfo"] = p
    pre_id(ev)
    fy, g = next((r for r in use if r["kind"] == "FY"), None), p.get("fy") or {}
    if fy:                                                       # 연간 예상이 바뀌었으면 가이던스 변천에도 적는다
        n = fy["now"]
        ev["guide"] = GD.add_rev(code, {"end": fy["end"], "rev": n.get("rev"), "opi": n.get("opi"), "ni": n.get("ni")}, day)
    elif g and is_rev(ev) and not p.get("unsure"):               # 실적 미리보기의 '연간'은 실적이지 새 예상이 아니다
        ev["guide"] = GD.add_rev(code, {"end": g["fy_end"] + "-28", "rev": g.get("rev"), "opi": g.get("op"), "ni": g.get("eps")}, day)
    ev["_text"] = text
    log("적시공시", code, p["what"], p["period"], p.get("src") or "AI", "· 원문에 없는 숫자" if p.get("unsure") else "", guide_status(ev) if is_rev(ev) else "")
    finish(ev, None)


def rev_catch(days=31):
    """지난 한 달의 수정 공시 원문(XBRL)을 한 번씩 읽어 가이던스 이력에 빠진 것·순이익이 빈 것을 채운다. 켤 때 한 번, **알림은 안 보낸다.**
    12/24 에 사이트의 회사 예상을 원문과 견주니 76곳 중 3곳(테크노플렉스 3449·메이지전기공업 3388·로열호텔 9713)이 고치기 전 값이고 4곳은 순이익이
    비었다 — 예전 판이 제목을 놓쳤거나, AI 가 매출·영업이익만 적어 순이익만 바뀐 수정은 '같은 값'으로 버렸다. 본 공시는 적어 두고 다시 안 받는다."""
    path = DATA / "rev_docs.json"
    try:
        seen = set(json.loads(path.read_text()))
    except (OSError, ValueError):
        seen = set()
    read = new = 0
    for back in range(days, -1, -1):                             # 옛것부터 — 앞 수정의 빈 칸이 먼저 차야 뒤엣것이 새 값인지 안다
        day = f"{datetime.now(JST) - timedelta(days=back):%Y-%m-%d}"
        for page in range(1, 40):
            try:
                got = fj.listing(day, page)
            except Exception as e:                               # noqa: BLE001
                log("수정 공시 되훑기 — 목록 실패", day, page, repr(e)[:80])
                break
            if not got:
                break
            for r in got:
                if not r["zip"] or r["zip"] in seen or not REV_TITLE.search(r["title"]) or PRE_SKIP.search(r["title"]):
                    continue
                time.sleep(0.3)
                try:
                    recs = fj.revised_from(fj.read_summary(http_get("https://www.release.tdnet.info/inbs/" + r["zip"], ua=BROWSER_UA, timeout=30, binary=True)) or {})
                except Exception as e:                           # noqa: BLE001
                    log("수정 공시 되훑기 — 원문 실패", r["code"], repr(e)[:80])
                    continue
                seen.add(r["zip"])
                read += 1
                fy = next((x for x in recs if x["kind"] == "FY" and (x["cons"] or GD.knows(r["code"], x))), None)
                if fy:
                    was = json.dumps(GD.revs(r["code"]))
                    GD.add_rev(r["code"], dict(fy["now"], end=fy["end"]), day)
                    new += was != json.dumps(GD.revs(r["code"]))
            time.sleep(0.3)
        put_file(path, json.dumps(sorted(seen)[-3000:]))
    log("수정 공시 되훑기 끝 — 새로 읽음", read, "· 이력에 더하거나 채움", new)


def rev_unhold(ev):
    """12/24 전에 '분기 숫자 대기'로 묶인 수정 공시 — 이제 안 기다린다. 예상이 움직였으면 보내고 아니면 접는다(켤 때 한 번, tg_resume 이 부른다).
    오늘 것은 켜자마자 jp_watch 가 목록에서 처음부터 다시 본다 — 여기서는 대기에서 빼기만 한다(둘이 겹치면 사유가 '이미 보냄'으로 덮인다)."""
    if ev["date"] != f"{datetime.now(JST):%Y-%m-%d}" or stale(datetime.fromisoformat(ev["published"])):
        try:
            ev["_text"] = brief.pdf_text(http_get(ev["url"], ua=BROWSER_UA, timeout=30, binary=True), 6)
            ev["preInfo"]["unsure"] = not brief.nums_in(ev["preInfo"]["rows"], ev["_text"])
        except Exception as e:                                   # noqa: BLE001
            log("적시공시 PDF 실패", ev["code"], repr(e)[:120])
        finish(dict(ev, _pend=True), None)
    with PEND_LOCK:
        PEND.pop(ev["id"], None)
        put_file(PEND_PATH, json.dumps(PEND, ensure_ascii=False, default=str))


def guide_told(ev):
    """결산단신의 '직전 예상'은 앞 결산단신 것이다. 그 뒤에 나온 수정 공시를 **이미 알렸으면** 그 값과 견준다 — 안 그러면 같은 상향·하향을 결산 때
    또 알린다(12/24). 알린 적 없는 수정(거른 회사)은 예전처럼 앞 결산단신과 견준다."""
    g, k = ev.get("guide"), ev["key"]
    if not g:
        return
    with H.lock:
        last = max((r[0] for r in H.rows_by_key.get(k, []) if r[0] < ev["date"] and (r[14:] or [1])[0] == 1), default="")       # 앞 결산 발표일(지나간 예정 줄 말고)
    got = list(GD.revs(ev["code"]).get(g["end"][:7]) or [])
    told = lambda d: f"{k}/pre|{d}" in TGDAY or f"{k}/pre-|{d}" in TGDAY           # noqa: E731
    if told(ev["date"]) and all(d != ev["date"] for d, _ in got):        # 결산단신을 먼저 읽은 날은 수정이 '같은 값'이라 장부에 없다 — 알린 글의 숫자로
        fy = f"{g['end'][:4]}년 {int(g['end'][5:7])}월기 연간"                             # 본결산 날 같이 낸 '막 끝난 해'의 수정과는 안 견준다
        with S.lock:
            p = next((e["preInfo"] for e in S.of(k) if e.get("date") == ev["date"] and e.get("t_tg") and is_rev(e)
                      and e["preInfo"].get("period") == fy), None)
        if p:
            now = {r["n"]: r["now"] for r in p["rows"]}
            got.append((ev["date"], [now.get(n) for n in ("매출", "영업이익", "순이익")]))
    for d, v in got:
        if last < d <= ev["date"] and (told(d) or d < ev["date"] and f"{k}|{d}" in TGDAY):   # 뒤엣것 = 12/24 전 꼬리표 없는 기록
            g.setdefault("prev0", g["prev"])                     # 보낼지(급상향인지)는 예전처럼 앞 결산단신과 견준다 — tg_pick
            g["prev"] = [q if w is None else w for q, w in zip(g["prev"] or [None] * 3, v)]       # 수정 공시에 없는 칸은 앞 결산 값


MONRT_PATH = DATA / "mon_rt.json"
try:
    MONRT = json.loads(MONRT_PATH.read_text(encoding="utf-8"))
except (OSError, ValueError):
    MONRT = {}
MONRT_LOCK = threading.Lock()


def monrt_put(code, name, day, url, rows, label):
    """방금 읽은 월차를 사이트로 — 3분 루프가 /api/mon 을 받아 data/monthly_rt_jp.json 으로, 빌드가 합친다(11/04 "월매출 실시간으로")."""
    with MONRT_LOCK:
        rec = MONRT.setdefault(code, {"name": name, "months": {}, "yoy_label": label})
        for r in rows:
            if r.get("yoy") is None and r.get("rev") is None:
                continue
            e = {"day": day, "doc": url, "metric": r.get("metric") or label or "売上高"}
            for k in ("yoy", "rev", "unit"):
                if r.get(k) is not None:
                    e[k] = r[k]
            cur = rec["months"].get(r["period"])
            if not cur or cur.get("day", "") <= day:
                rec["months"][r["period"]] = e
        put_file(MONRT_PATH, json.dumps(MONRT, ensure_ascii=False))


def mon_ai_rows(blob, code, name, day, title):
    """표 규칙이 못 읽은 월차 PDF 를 그 자리에서 AI 로 — 글자만 넘기고, 돌려받은 숫자가 원문에 그대로 있을 때만(ai_mon 과 같은 검산)."""
    import ai_mon
    try:
        tx = "\n".join(pdftext.extract_lines(blob, 4))[:ai_mon.CHARS]
    except Exception:                                            # noqa: BLE001
        return []
    if len(tx) < 60:
        return []
    items = f"### 공시번호 1 — {code} {name} · 공시일 {day} · {title}\n{tx}"
    try:
        ans = brief._ask_plain(ai_mon.PROMPT.format(items=items), 90)
    except Exception as e:                                       # noqa: BLE001
        log("월차 AI 실패", code, repr(e)[:120])
        return []
    m = re.search(r"\{.*\}", ans or "", re.S)
    try:
        r = (json.loads(m.group(0)) if m else {}).get("1") or {}
    except ValueError:
        return []
    out = []
    for p, v in (r.get("months") or {}).items():
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", p or "") or p >= day[:7]:
            continue
        yoy, rev = v.get("yoy"), v.get("rev")
        ok_y = isinstance(yoy, (int, float)) and 30 <= yoy <= 300 and ai_mon.num_in(tx, yoy)
        ok_r = isinstance(rev, (int, float)) and rev > 0 and ai_mon.num_in(tx, rev)
        if ok_y or ok_r:
            out.append({"period": p, "yoy": float(yoy) if ok_y else None, "rev": rev if ok_r else None,
                        "metric": (r.get("metric") or "") + ("" if "売上" in (r.get("metric") or "") else "売上高")})
    return out


MON_TG_MIN = 15            # 월차 텔레그램 — 전년비 +15% 이상(회원님 11/22: "YoY +15% 이상인 것들은 텔레로 바로")
MON_OK = re.compile(r"売上|営業収益|営業収入|取扱高|販売高|月商|前年|昨対|全社|全店|既存店|月次|百万円|千円")


def mon_rows_ok(rows):
    """사이트 빌드(`build._tdnet_series`)와 같은 거름 — 매출성 이름표만(全社合計·全店·百万円·月次 포함), 이름표에 해가 박힌 줄
    (「全店Sep.2023-」 = 2년 전 대비)·한국어 이름표 줄(옛 해석기가 제목만 보고 읽은 것)·0 이하·석 달 넘게 같은 값은 버린다."""
    out = [r for r in rows if r.get("yoy") is not None and r["yoy"] > 0
           and (not r.get("metric") or (MON_OK.search(r["metric"]) and not re.search(r"(19|20)\d\d|[가-힣]", r["metric"])))]
    by = {}
    for r in out:
        by.setdefault(r.get("metric") or "", []).append(r)
    bad = set()
    for lab, rs in by.items():
        rs.sort(key=lambda r: r["period"])
        for i in range(len(rs) - 2):
            if rs[i]["yoy"] == rs[i + 1]["yoy"] == rs[i + 2]["yoy"]:
                bad.add(lab)
    return [r for r in out if (r.get("metric") or "") not in bad]


def mon_send(ev, replay=False, _try=0):
    """월차 한 건을 텔레그램으로 — TDnet 월차·회사 IR 월차 공용. 업종·시총 거름(tg_pick)을 지나고 전년비 +15% 이상일 때만."""
    send, why = tg_pick(ev, [])
    if send and ev["mon"]["yoy"] < MON_TG_MIN and not replay:
        send, why = False, f"월차 {pct(ev['mon']['yoy'])} (+{MON_TG_MIN}% 미만)"
    log(f"월차 {ev['code']} {ev['name']} {ev['mon']['period']} {ev['mon']['base']} {pct(ev['mon']['yoy'])} · "
        f"텔레그램 {'보냄' if send or replay else '안 보냄'} ({why}) · {ev['src']}")
    if not (send or replay):
        mon_done(ev)
        return
    pngs = []
    if H.html:
        try:
            pngs = shot.render(dict({k: v for k, v in ev.items() if not k.startswith("_")}, onlySeg="mon")) or []
        except Exception:                                        # noqa: BLE001
            log("월차 그림 실패", ev["code"], traceback.format_exc(limit=2))
    ids = TG.send_album(("🧪 <i>지난 공시 다시 보내기(시험)</i>\n" if replay else "") + caption(ev), pngs)
    if replay:
        return
    if not TG.lost(ids):
        mon_done(ev)
    elif _try < len(TG_AGAIN):                                   # 한 곳도 못 갔다 — 뒤에 다시(실적 알림의 tg_again 과 같은 간격)
        log("월차가 텔레그램에 못 감 — 다시", ev["code"], f"{TG_AGAIN[_try] // 60}분 뒤")
        t = threading.Timer(TG_AGAIN[_try], POOL.submit, (safe, mon_send, ev, replay, _try + 1))
        t.daemon = True
        t.start()


def site_mon_alerts(old, new):
    """**TDnet 에 안 내는 회사**(유니클로·니토리·세븐&아이처럼 회사 IR·기사로만 나오는 월차) — 사이트 자료를 20분마다 새로 받을 때
    새 달이 생긴 회사를 같은 규칙으로 텔레그램에 보낸다(11/22). TDnet 월차는 jp_mon_process 가 3초 감시로 이미 보낸다."""
    # old: 이번에 값이 바뀐 회사의 옛 값 {코드: 값 또는 None}(pack.child_refresh). 켜고 처음 받은 것이면 None
    if not old:
        return                                                    # 켜자마자 지난 것을 한꺼번에 쏘지 않는다
    o_num, n_num = old, new.get("monthlyNum") or {}
    cut = (datetime.now(JST) - timedelta(days=70)).strftime("%Y-%m")
    names = {r[2]: (r[3] or r[4]) for r in (new.get("monthly") or []) if len(r) > 4}
    for code in old:
        v = n_num.get(code)
        if not v:
            continue
        src = (v.get("src") or "") + " " + (v.get("historySrc") or "")
        if "TDnet" in (v.get("src") or "") or not v.get("m"):
            continue
        last = v["m"][-1]
        prev = (o_num.get(code) or {}).get("m") or []
        if last[2] is None or last[0] < cut or (prev and prev[-1][0] >= last[0]):
            continue
        base = v.get("historyBase") or v.get("base") or ""
        if not mon_new((code, last[0])):
            continue
        name = v.get("name") or names.get(code, "")
        ev = base_event("jp", code, name, datetime.now(JST).strftime("%Y-%m-%d %H:%M"), JST,
                        "회사 IR 월차" if "IR" in src else "월차(사이트)", v.get("doc") or "", f"{last[0]} 월차")
        ev["mon"] = {"period": last[0], "base": base, "yoy": last[2] - 100,
                     "rows": [list(r[:4]) for r in v["m"][-24:]], "other": ""}
        safe(mon_send, ev)                                       # 끌 때 다 보내기를 기다려 준다(이 월차는 다시 켜면 못 줍는다)


def mon_series_pick(code, series):
    """표의 전년비 줄(montable 의 series) 중 사이트 화면 이력과 같은 줄 -> rows(사이트 이력 + 이번 공시의 새 달) 또는 None."""
    hist = {r[0]: r[2] for r in (((H.D.get("monthlyNum") or {}).get(code) or {}).get("m") or []) if r[2] is not None}
    if not hist or not series:
        return None
    ok = []
    for lab, mm in series.items():
        if re.search(r'客数|客単価|店舗数|会員数|稼働|件数|人数|台数', lab):
            continue
        ov = [p for p in mm if p in hist]
        if len(ov) >= 3 and all(abs(mm[p] - hist[p]) < 0.15 for p in ov):
            ok.append((len(ov), lab))
        elif len(ov) == 2 and all(abs(mm[p] - hist[p]) <= 0.05 for p in ov):
            ok.append((2, lab))
    if not ok or (max(ok)[0] == 2 and len(ok) > 1):
        return None
    lab = max(ok)[1]
    merged = dict(hist)
    merged.update(series[lab])
    return [{"period": p, "yoy": v, "metric": lab} for p, v in sorted(merged.items())][-24:]


def jp_mon_process(row, day, replay=False):
    """월차 — 표를 읽어 최근 달의 전년비. 기존점 우선. +15% 이상이면 알림(회원님 10/30 +10% → 11/22 +15%).
    표 읽기는 저장소의 montable — 12/15 첫 달 한 칸 표(핏이지 212A)·두 단 표 아랫단을 읽게 고친 판을 이 서버에도 올렸다."""
    code = row["code"]
    if H.skip("jp", code, row["name"]):
        return
    url = "https://www.release.tdnet.info/inbs/" + row["pdf"]
    try:
        blob = http_get(url, ua=BROWSER_UA, timeout=30, binary=True)
        got = montable.read(blob, day, title=row["title"], prefer_poppler=True)   # 사이트와 같이 poppler 먼저(11/22 대조값 2/2·3/3)
    except Exception as e:                                       # noqa: BLE001
        log("월차 PDF 실패", code, repr(e)[:120])
        return
    rows = mon_rows_ok((got or {}).get("rows") or [])
    # **사이트 화면이 잇는 계열과 같은 줄을 먼저 쓴다**(11/23, build.apply_series_match 와 같은 잣대). 표의 첫 줄만 쓰면 이온(자회사 표)·
    # 돈키호테(全店/既存店 두 줄, 첫 줄은 7월 값)처럼 엉뚱한 숫자로 알림이 갔다. 이력과 석 달 넘게 0.15 안(두 달이면 0.05 안·유일)에서 맞는 줄.
    hit = mon_series_pick(code, (got or {}).get("series") or {})
    if hit:
        rows, got = hit, {"yoy_label": hit[0]["metric"], "_site": True}
    if not rows:
        # 표 규칙이 못 읽으면 **그 자리에서** AI 로 — 예전엔 GitHub 의 AI 판독 줄(30분 바퀴)에 서서 숫자가 한참 늦었다(11/04)
        rows = mon_ai_rows(blob, code, row["name"], day, row["title"])
        got = {"yoy_label": rows[0]["metric"] if rows else ""}
        log("월차 표 못 읽음 → AI", code, row["title"][:40], f"{len(rows)}달" if rows else "실패")
        if not rows:
            return
    try:
        monrt_put(code, row["name"], day, url, rows, (got or {}).get("yoy_label") or "")
    except Exception:                                            # noqa: BLE001
        log("월차 보관 실패", code, traceback.format_exc(limit=1))
    last = max(r["period"] for r in rows)
    now = [r for r in rows if r["period"] == last]
    lab = lambda r: (r.get("metric") or "") + " " + (got.get("yoy_label") or "")     # noqa: E731
    pick = next((r for r in now if "既存" in lab(r)), None) or next((r for r in now if "全店" in lab(r)), None) or now[0]
    base = "기존점" if "既存" in lab(pick) else "전점" if "全店" in lab(pick) else ""
    if got.get("_site"):
        base = ((H.D.get("monthlyNum") or {}).get(code) or {}).get("historyBase") or base
    other = next((r for r in now if r is not pick and "全店" in lab(r)), None)
    if not replay and not mon_new((code, last)):
        return
    ev = base_event("jp", code, row["name"], f"{day} {row['time']}", JST, "TDnet 월차", url, row["title"])
    ev["replay"] = replay
    series = [[r["period"], r.get("rev"), r["yoy"], 0] for r in rows if lab(r) == lab(pick)]
    ev["mon"] = {"period": last, "base": base, "yoy": pick["yoy"] - 100, "rows": series,
                 "other": f"전점 {pct(other['yoy'] - 100)}" if other else ""}
    mon_send(ev, replay)


def jp_watch():
    seen = set()
    first = True
    while True:
        t0 = time.time()
        day = datetime.now(JST).strftime("%Y-%m-%d")
        try:
            # **첫 쪽만 보면 15시에 놓친다.** 결산 공시가 15:00 에 수백 건 한꺼번에 올라와 한 쪽(100건) 밖으로 밀린다 —
            # TDK(6762, 10/30)가 그렇게 빠졌다. 새 줄이 하나도 없는 쪽이 나올 때까지 넘겨 본다(켤 때는 그날 전부).
            rows_all = []
            for page in range(1, 30):
                got = fj.listing(day, page)
                if not got:
                    break
                fresh = [r for r in got if (day, r["code"], r["time"], r["title"]) not in seen]
                rows_all += fresh
                if not fresh and not first:
                    break
            # **한꺼번에 쏟아지면 시총 큰 회사부터 줄을 세운다(11/24).** 15:30 에 수백 건이 같이 뜨는데 목록 차례대로 8줄에 넣어,
            # 11/13 15:30 발송 131건의 중앙값이 13분이었다(큰 회사도 작은 회사 뒤에서 기다렸다). 차례만 바꾼다 — 빼는 것은 없다.
            if len(rows_all) > 8:
                with H.lock:
                    capof = {r["code"]: max(((x[11] or 0) for x in H.rows_by_key.get("jp:" + r["code"]) or []), default=0)
                             for r in rows_all}
                rows_all.sort(key=lambda r: -capof.get(r["code"], 0))    # 안정 정렬 — 시총 모르는 것은 목록 차례 그대로 뒤에
            tan = lambda r: r["zip"] and fj.TANSHIN.search(r["title"]) and not fj.NOT_TANSHIN.search(r["title"])   # noqa: E731
            TAN.update({(day, r["code"]): f"jp:{r['code']}:{day} {r['time']}" for r in rows_all if tan(r)})
            rev = lambda r: REV_TITLE.search(r["title"]) and not PRE_SKIP.search(r["title"])     # noqa: E731
            REVX.update((day, r["code"], r["time"]) for r in rows_all if r["zip"] and rev(r))
            for r in rows_all:
                k = (day, r["code"], r["time"], r["title"])
                if k in seen:
                    continue
                seen.add(k)
                if first and (not r["time"] or stale(datetime.strptime(f"{day} {r['time']}", "%Y-%m-%d %H:%M").replace(tzinfo=JST))):
                    continue
                t = r["title"]
                if ETF_TITLE.search(t):                           # ETF·ETN 결산단신 — 회사가 아니다
                    continue
                if tan(r):
                    POOL.submit(safe, jp_process, r, day)
                elif rev(r) and not r["zip"] and (day, r["code"], r["time"]) in REVX:
                    log("수정 공시의 설명자료 — 본 공시를 읽는다", r["code"], t[:40])     # AI 가 잘못 읽으면 하향이 상향으로 나간다
                elif PRE_RE.search(t) and not PRE_SKIP.search(t) and r.get("pdf"):
                    POOL.submit(safe, jp_pre_process, r, day)         # 결산단신 전 실적 속보·예상 수정(회원님 10/30)
                elif jt.is_monthly(t) and r.get("pdf"):
                    POOL.submit(safe, jp_mon_process, r, day)         # 월차
            first = False
        except Exception as e:                                   # noqa: BLE001
            log("일본 목록:", e)
            time.sleep(5)
        time.sleep(max(0.2, pace(JP_EVERY, "jp") - (time.time() - t0)))


# ── 홍콩 ────────────────────────────────────────────────────────────────
# 실적 공시 분류에 같이 걸려 오는 안내 공시(설명회 소집·이사회 날짜 등)는 실적이 아니다.
HK_NOT = re.compile(r"CONVEN|PRESENTATION|BRIEFING|BOARD MEETING|DATE OF|NOTICE OF|POSTPONE|DELAY|"
                    r"說明會|業績會|董事會會議", re.I)


# **홍콩 PDF 는 목록에 뜬 직후 한동안 404 다 — 다시 받는다(11/24).** 목록에 오른 지 1분 안에 PDF 를 한 번 받아 보고 404 면 그대로
# 숫자 없이 넘겨, 저우다푸·즈후·빌리빌리·바오쭌이 사이트 이력에 숫자가 생길 때까지 40~47분 보류됐다. 같은 주소가 두 시간 뒤에는
# 200 이었다(직접 받아 확인). 여섯 번, 여섯 분 남짓 다시 받아 보고 그래도 안 되면 예전처럼 숫자 없이 넘긴다. 타이머라 POOL 을 안 붙잡는다.
HK_PDF_WAITS = (15, 30, 45, 60, 90, 120)


def hk_process(ev, _try=0):
    """홍콩은 숫자를 못 읽지만(PDF) 회사 설명은 PDF 글에서 뽑는다."""
    if brief.enabled() and ev.get("url", "").lower().endswith(".pdf"):
        try:
            ev["_text"] = brief.hk_text(http_get(ev["url"], ua="Mozilla/5.0", timeout=30, binary=True))
            log("홍콩 PDF", ev["code"], "글", len(ev["_text"]), f"· 다시 받기 {_try}번" if _try else "")
        except Exception as e:                                   # noqa: BLE001
            log("홍콩 PDF 실패", ev["code"], e, f"· 다시 받기 {_try}번" if _try else "")
            if _try < len(HK_PDF_WAITS):
                threading.Timer(HK_PDF_WAITS[_try], POOL.submit, (safe, hk_process, ev, _try + 1)).start()
                return
    finish(ev, None)


def hk_watch():
    seen = set()
    sent = set()
    first = True
    while True:
        t0 = time.time()
        today = datetime.now(HKT).date()
        try:
            for r in hk.fetch_day(today):
                k = (r["date"], r["code"], r["time"], r["fy"])
                if k in seen:
                    continue
                seen.add(k)
                if not r["time"] or first and stale(datetime.strptime(f"{r['date']} {r['time']}", "%Y-%m-%d %H:%M").replace(tzinfo=HKT)):
                    sent.add((r["date"], r["code"]))
                    continue
                if HK_NOT.search(r["fy"] or "") or (r["date"], r["code"]) in sent:
                    continue
                sent.add((r["date"], r["code"]))
                if H.skip("hk", r["code"], r["name"]):
                    continue
                ev = base_event("hk", r["code"], r["name"], f"{r['date']} {r['time']}", HKT,
                                "HKEXnews 실적 공시", r["link"], r["fy"])
                POOL.submit(safe, hk_process, ev)
            first = False
        except Exception as e:                                   # noqa: BLE001
            log("홍콩:", e)
            time.sleep(10)
        time.sleep(max(1, pace(HK_EVERY, "hk") - (time.time() - t0)))


ALERTS = {"n": 0, "lock": threading.Lock()}             # 지금 처리 중인 실적 알림 수 — 끄기 전에 다 보내고 끈다


def safe(fn, *a):
    alert = fn.__name__ in ("us_process", "jp_process", "jp_pre_process", "jp_mon_process", "hk_process",
                            "pr_process", "finish", "mon_send", "rev_unhold")      # 보도자료·숫자 대기에서 풀린 알림이 빠져 보내는 중에 꺼졌다(12/24)
    if alert:
        with ALERTS["lock"]:
            ALERTS["n"] += 1
    try:
        fn(*a)
    except Exception:                                            # noqa: BLE001
        log("작업 실패", fn.__name__, traceback.format_exc(limit=3))
    finally:
        if alert:
            with ALERTS["lock"]:
                ALERTS["n"] -= 1


def on_term(*_):
    """새 판으로 바꿀 때(SIGTERM) — 처리 중인 알림을 다 보내고, 쌓던 것을 적어 두고 끈다(회원님 10/30: "교란 없게").
    새 서버는 켜지자마자 지난 20분 공시를 다시 보고(보내기 전에 끊긴 것은 다시 보낸다), 하던 큰 일은 이어 간다."""
    log("끄기 요청 — 처리 중 알림", ALERTS["n"], "건을 마치고 끈다")
    t0 = STOPPING[0] = time.time()
    while ALERTS["n"] > 0 and time.time() - t0 < 40:
        time.sleep(0.5)
    try:
        with JH_LOCK:
            put_file(JH_PATH, jh_dump())
    except Exception:                                            # noqa: BLE001
        pass
    try:
        put_now()                                                # 가이던스 장부(20초 묶음)
    except Exception:                                            # noqa: BLE001
        pass
    try:
        S.flush()                                                # 모아 두던 알림 기록(20초 묶음)을 바로 쓴다
    except Exception:                                            # noqa: BLE001
        pass
    os._exit(0)


# ── 다시 보내기(시험) ──────────────────────────────────────────────────
# 저장소 맨 위 replay.txt 를 고치면(첫 줄 = 아무 새 이름, 다음 줄 = "us 3" · "jp 2" · "hk 2")
# 오늘 나온 실제 공시 몇 건을 지금 모양으로 다시 그려 텔레그램에만 보낸다. 서버가 켜질 때
# 이미 있던 이름은 안 돌린다. railway.json 의 watchPatterns 밖이라 재배포도 안 일어난다.
REPLAY_URL = "https://api.github.com/repos/CBturbomax/Earning-Samurai-Calendar/contents/replay.txt?ref=main"


def replay_run(lines):
    for ln in lines:
        f = re.match(r"segfill\s+(\d+)", ln.strip())
        if f:
            segfill(int(f.group(1)))
            continue
        f = re.match(r"segfill\s+([A-Z][A-Z.\-,]*)$", ln.strip())    # 종목을 콕 집어 — segfill INTC,AMD
        if f:
            segfill(50, {"us:" + t for t in f.group(1).split(",") if t})
            continue
        f = re.match(r"jpcode\s+(\w+)", ln.strip())
        if f:
            for back in range(0, 5):
                day = (datetime.now(JST) - timedelta(days=back)).strftime("%Y-%m-%d")
                rows = []
                for page in range(1, 8):
                    got = fj.listing(day, page)
                    if not got:
                        break
                    rows += got
                hit = [r for r in rows if r["code"] == f.group(1) and fj.TANSHIN.search(r["title"]) and r["zip"]]
                if hit:
                    jp_process(hit[0], day, True)
                    break
            continue
        f = re.match(r"jpday$", ln.strip())                    # 오늘 일본 결산단신 중 아직 안 보낸 것 전부 — 놓친 것 메우기
        if f:
            day = datetime.now(JST).strftime("%Y-%m-%d")
            rows = []
            for page in range(1, 40):
                got = fj.listing(day, page)
                if not got:
                    break
                rows += got
            hit = [r for r in rows if fj.TANSHIN.search(r["title"]) and not fj.NOT_TANSHIN.search(r["title"]) and r["zip"]]
            log("오늘 일본 결산단신 다시 훑기", len(hit), "건")
            for r in hit:
                POOL.submit(safe, jp_process, r, day)
            continue
        f = re.match(r"jp(pre|mon)\s+(\w+)", ln.strip())         # 시험 — 최근 닷새 안의 그 종목 적시공시·월차를 다시
        if f:
            for back in range(0, 6 if f.group(1) == "pre" else 32):
                day = (datetime.now(JST) - timedelta(days=back)).strftime("%Y-%m-%d")
                rows = []
                for page in range(1, 12):
                    got = fj.listing(day, page)
                    if not got:
                        break
                    rows += got
                fn = (lambda t: PRE_RE.search(t) and not PRE_SKIP.search(t)) if f.group(1) == "pre" else jt.is_monthly
                hit = [r for r in rows if r["code"] == f.group(2) and fn(r["title"]) and r.get("pdf")]
                if hit:
                    (jp_pre_process if f.group(1) == "pre" else jp_mon_process)(hit[0], day, True)
                    break
            continue
        f = re.match(r"serfill\s+(\d+)", ln.strip())
        if f:
            serfill(int(f.group(1)))
            continue
        f = re.match(r"probe\s+(\S+)", ln.strip())          # 서버에서만 닿는 주소를 떠본다(로그에 상태·앞머리)
        if f:
            try:
                b = http_get(f.group(1), ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0", timeout=30, binary=True)
                log("떠보기", f.group(1), len(b or b""), repr((b or b"")[:300]))
            except Exception as e:                               # noqa: BLE001
                log("떠보기 실패", f.group(1), repr(e)[:200])
            continue
        f = re.match(r"jphist\s+(\d+)", ln.strip())
        if f:
            threading.Thread(target=jphist, args=(int(f.group(1)),), daemon=True, name="jphist").start()   # 몇 시간짜리 — 다음 줄을 막지 않게
            continue
        f = re.match(r"xbrldump\s+(\w+)", ln.strip())         # 진단 — 최신 결산단신 zip 의 요약 파일·예상 문맥을 로그에
        if f:
            try:
                code = f.group(1)
                j = json.loads(http_get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=10", ua=BROWSER_UA, timeout=30))
                items = [it.get("Tdnet", it) for it in j.get("items") or []]
                hit = next((it for it in items if fj.TANSHIN.search(it.get("title") or "") and not fj.NOT_TANSHIN.search(it.get("title") or "") and it.get("url_xbrl")), None)
                fn = hit["url_xbrl"].rsplit("/", 1)[-1]
                blob = http_get("https://www.release.tdnet.info/inbs/" + fn, ua=BROWSER_UA, timeout=60, binary=True)
                import zipfile
                z = zipfile.ZipFile(io.BytesIO(blob))
                log("xbrldump", code, fn, [n for n in z.namelist() if "Summary" in n])
                for n in z.namelist():
                    if "Summary" not in n or not n.lower().endswith((".htm", ".xbrl")):
                        continue
                    t = z.read(n).decode("utf-8", "replace")
                    ctx = sorted(set(re.findall(r'contextRef="([^"]*Forecast[^"]*)"', t)))
                    nf = len(re.findall(r"<ix:nonFraction\b", t, re.I))
                    log("xbrldump", n.rsplit("/", 1)[-1], "nonFraction", nf, "Forecast 문맥", ctx[:12])
                    i = t.find("Q3Duration_ConsolidatedMember_Forecast")
                    if i > 0:
                        log("xbrldump 원문", t[max(0, i - 300):i + 200].replace("\n", " "))
                vals = fj.read_summary(blob) or {}
                log("xbrldump 항목", sorted(vals)[:40])
            except Exception as e:                               # noqa: BLE001
                log("xbrldump 실패", repr(e)[:200])
            continue
        if ln.strip() == "auditfill":                   # 빌드가 찾은 빈칸 — 사업부 뒤처진 미국 회사 다시 읽기
            threading.Thread(target=safe, args=(audit_fill,), daemon=True, name="auditfill").start()
        if ln.strip() == "irhist":
            threading.Thread(target=safe, args=(irhist,), daemon=True, name="irhist").start()
        if ln.strip() == "jphistrev":                   # 업적예상 수정 공시만 2017년치부터(가이던스 변천의 '수정' 막대)
            threading.Thread(target=safe, args=(jphist, 4000, "2017-01-01", True), daemon=True, name="jphistrev").start()
            continue
        if ln.strip() == "jphistgp":                    # 옛 결산단신에서 매출총이익만 다시(실적 차트 GPM, 12/21) — 2시간 루프와 무관하게 끝까지
            threading.Thread(target=safe, args=(jphist, 4000, "2017-01-01", False, True), daemon=True, name="jphistgp").start()
            continue
        if ln.strip() == "jphistagain":                 # 판독 규칙을 고쳤다 — 옛 결산단신을 처음부터 다시(가이던스 빈칸)
            with JH_LOCK:
                JH["done"] = []
            threading.Thread(target=safe, args=(jphist, 4000), daemon=True, name="jphist").start()
            continue
        if ln.strip() == "guideaudit":
            REPORT["sent"] = ""
            GA_SEEN.clear()                                      # 손으로 건 점검은 쉬던 곳도 다시 본다
            guide_audit()
            continue
        f = re.match(r"guideus\s+(\d+)", ln.strip())
        if f:
            guidefill_us(int(f.group(1)))
            continue
        f = re.match(r"segfilljp\s+(\d+)", ln.strip())
        if f:
            segfill_jp(int(f.group(1)))
            continue
        m = re.match(r"(us|jp|hk)\s+(\d+)", ln.strip())
        if not m:
            continue
        mkt, n = m.group(1), min(int(m.group(2)), 5)
        if mkt == "us":
            xml = http_get(FEED.format(form="8-K").replace("count=40", "count=100"), timeout=15)
            got = 0
            for e in ENTRY.findall(xml):
                if "2.02" not in html.unescape(e) or got >= n:
                    continue
                acc = re.search(r"AccNo:\s*</b>\s*([\d-]+)|AccNo:\s*([\d-]+)", html.unescape(e))
                t = re.search(r"<title>[^<]*?-\s*(.*?)\s*\((\d{10})\)", e)
                upd = re.search(r"<updated>([^<]+)</updated>", e)
                if acc and t and upd and cik_ticker().get(int(t.group(2))):
                    us_process(int(t.group(2)), acc.group(1) or acc.group(2), html.unescape(t.group(1)), upd.group(1), True)
                    got += 1
        elif mkt == "jp":
            for back in range(0, 5):
                day = (datetime.now(JST) - timedelta(days=back)).strftime("%Y-%m-%d")
                rows = [r for r in fj.listing(day, 1) if fj.TANSHIN.search(r["title"])
                        and not fj.NOT_TANSHIN.search(r["title"]) and r["zip"] and not H.skip("jp", r["code"], r["name"])]
                if rows:
                    for r in rows[:n]:
                        jp_process(r, day, True)
                    break
        else:
            for back in range(0, 4):
                d = (datetime.now(HKT) - timedelta(days=back)).date()
                rows = [r for r in hk.fetch_day(d) if r["time"] and not HK_NOT.search(r["fy"] or "")
                        and not H.skip("hk", r["code"], r["name"])]
                if rows:
                    for r in sorted(rows, key=lambda r: -((H.row(f"hk:{r['code']}") or [0] * 12)[11] or 0))[:n]:
                        ev = base_event("hk", r["code"], r["name"], f"{r['date']} {r['time']}", HKT,
                                        "HKEXnews 실적 공시", r["link"], r["fy"])
                        ev["replay"] = True
                        hk_process(ev)
                    break


def replay_loop():
    path = DATA / "replay_id"
    try:
        last = path.read_text().strip()
    except OSError:
        last = None
    while True:
        try:
            req = urllib.request.Request(REPLAY_URL, headers={"Accept": "application/vnd.github.raw",
                                                               "User-Agent": "earning-samurai"})
            with urllib.request.urlopen(req, timeout=20) as r:
                lines = r.read().decode().splitlines()
            rid = lines[0].strip() if lines else ""
            if rid and rid != last:
                path.write_text(rid)
                if last is not None:
                    log("다시 보내기 요청", rid, lines[1:])
                    threading.Thread(target=safe, args=(replay_run, lines[1:]), daemon=True).start()   # 긴 일이 다음 요청을 막지 않게
                last = rid
        except Exception as e:                                   # noqa: BLE001
            if "404" not in str(e):
                log("다시 보내기:", e)
            if last is None:
                last = ""
        time.sleep(90)


SEGKO_PATH = DATA / "seg_ko_extra.json"
try:
    SEGKO = json.loads(SEGKO_PATH.read_text())
except (OSError, ValueError):
    SEGKO = {}


def segko_loop():
    """사이트 부문 이름 중 아직 일·중 원문으로 남은 것 — AI 로 옮겨 /api/segko 로 내준다(빌드가 받아 쓴다)."""
    cjk = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
    tries = collections.Counter()                                 # 세 번 못 옮긴 이름은 다시 안 묻는다(AI 를 10분마다 헛불렀다, 11/28)
    time.sleep(120)
    while True:
        hangul = re.compile(r"[\uac00-\ud7a3]")
        with H.lock:
            # 일·중 원문, 그리고 일본·홍콩 회사의 영문 부문 이름(Real Estate Lease Business)도 한국어로.
            # 미국 회사의 영어 부문 이름도 한국어로(회원님 10/30: 인텔 'Client Computing' 이 영어로 남았다).
            # 지역별 매출(geo)·수주(ord) 그림의 이름도 본다(11/16) — 사업부(seg)만 보던 탓에 Appier 「北東アジア地域」가 원문으로 남았다.
            names = {n for kind in ("seg", "geo", "ord") for k, v in (H.D.get(kind) or {}).items()
                     for n in (v.get("names") if isinstance(v, dict) else None) or []
                     if isinstance(n, str) and n not in SEGKO and not hangul.search(n)}
        names = sorted((n for n in names if tries[n] < 3), key=lambda n: (not cjk.search(n), n))[:1600]
        for i in range(0, len(names), 40):
            tries.update(names[i:i + 40])
            got = brief.translate_names(names[i:i + 40])
            if got:
                SEGKO.update(got)
                put_file(SEGKO_PATH, json.dumps(SEGKO, ensure_ascii=False))
                log("부문 이름 번역", len(got), "개")
        time.sleep(600)


def audit_fill():
    """빌드가 적은 빈칸 점검(data/audit_gaps.json)의 '사업부가 실적보다 뒤처진' 미국 회사를 보도자료로 다시 읽는다.
    회원님(11/01): "내가 일일이 말하지 않아도 빠진 회사를 다 잡아내게." 시총 5천억 원 이상, 한 번에 80곳.

    **실시간 서버에서는 돌리지 않는다**(11/04) — 80곳의 8-K 를 SEC 에서 한꺼번에 받다 보니 이 서버 IP 가 SEC 에 막혀(429·시간 초과)
    정작 속보(8-K 피드)를 몇 시간씩 못 봤다. 같은 빈칸은 GitHub 의 AI 빈칸 메우기(ai_fill)·사업부 판독(ai_seg)이 다른 IP 에서 메운다.
    이 서버의 SEC 몫은 속보 피드와 그 공시 한 장 읽기뿐이다. 꼭 돌려야 하면 Railway 변수 RT_SEC_FILL=1."""
    if os.environ.get("RT_SEC_FILL") != "1":
        return
    try:
        j = json.loads(http_get(RAW + "audit_gaps.json", timeout=30))
    except Exception as e:                                       # noqa: BLE001
        log("빈칸 점검 받기 실패", repr(e)[:80])
        return
    keys = [r[0] for r in (j.get("items") or {}).get("seg", []) if r[0].startswith("us:") and r[1] >= 0.5][:80]
    log("빈칸 점검: 사업부 뒤처진 미국 회사", len(keys), "곳 다시 읽기", " ".join(k[3:] for k in keys[:12]))
    if keys:
        segfill(len(keys), set(keys))


# ── 뒤늦게 확인된 사업부·지역·수주는 그 장표만 답장으로 보강(회원님 11/03) ─────────────
# 속보를 보낼 때 이번 분기 칸이 사이트에 없던 그림(사업부·지역·수주)을 적어 두고, 사이트가 다시 빌드될 때마다(history_loop)
# 그 칸이 생겼는지 본다. 생기면 그 그림 하나만 원래 알림에 답장으로 보낸다. 열흘이 지나면 그만 본다.
LATE_PATH = DATA / "late_fill.json"
try:
    LATE = json.loads(LATE_PATH.read_text())
except (OSError, ValueError):
    LATE = {}
LATE_KINDS = (("seg", "segchart", "사업부별 매출"), ("sop", "sopchart", "사업부별 이익·이익률"), ("geo", "geochart", "지역별 매출"), ("ord", "ordchart", "수주·수주잔고"))


def _has_label(rec, lab, half=False):
    """half: 반기 칸도 그 분기로 친다(사업부 이익을 반기에만 내는 회사 — 2Q26 = 1H26, 4Q26 = 2H26). shot.py 의 sopNow 와 같은 셈."""
    m = re.match(r"([24])Q(\d\d)$", lab or "") if half else None
    labs = {lab, f"{int(m.group(1)) // 2}H{m.group(2)}"} if m else {lab}
    return bool(rec) and any(r and r[0] in labs and any(v is not None for v in r[1:]) for r in rec.get("pts") or [])


def late_note(ev, ids):
    lab = (ev.get("point") or [None])[0]
    if not lab or not ids:
        return
    key = ev["key"]
    # 그 분기 칸이 사이트에 없는 그림만 — 기록 자체가 없던 회사도 넣는다(생기면 보낸다, 안 생기면 열흘 뒤 조용히 지운다)
    miss = [k for k, _o, _n in LATE_KINDS if not _has_label((H.D.get(k) or {}).get(key), lab, k == "sop")]
    if "seg" in miss and ev.get("segPoint"):
        miss.remove("seg")                                       # 속보 때 이미 보도자료 사업부를 얹어 보냈다
    if not miss:
        return
    LATE[key] = {"ids": ids, "lab": lab, "miss": miss, "t": now_iso(), "name": ev.get("name") or ev["code"],
                 "ev": {k: ev[k] for k in ("mkt", "code", "key", "name", "cur") if k in ev}}
    put_file(LATE_PATH, json.dumps(LATE, ensure_ascii=False))


def late_check():
    if not LATE or not H.html:
        return
    changed = False
    for key, rec in list(LATE.items()):
        try:
            old = (datetime.now(timezone.utc) - datetime.fromisoformat(rec["t"])).days
        except (ValueError, TypeError):
            old = 99
        if old > 10:
            LATE.pop(key, None)
            changed = True
            continue
        for kind, only, ko in LATE_KINDS:
            if kind not in rec["miss"] or not _has_label((H.D.get(kind) or {}).get(key), rec["lab"], kind == "sop"):
                continue
            try:
                png = (shot.render(dict(rec["ev"], onlySeg=only)) or [None])[0]
            except Exception:                                    # noqa: BLE001
                png = None
            if png:
                TG.reply(rec["ids"], f"<b>{html.escape(rec['name'])}</b> {rec['lab']} {ko} — 뒤늦게 확인돼 보강합니다", png)
                log("보강", key, rec["lab"], ko)
            rec["miss"].remove(kind)
            changed = True
        if not rec["miss"]:
            LATE.pop(key, None)
    if changed:
        put_file(LATE_PATH, json.dumps(LATE, ensure_ascii=False))


def fill_loop():
    """끊겨도 저절로 이어 간다 — 재배포로 서버가 다시 켜지면 하던 큰 일(옛 결산단신)이 멈췄고, 이번 분기 부문
    메우기도 사람이 다시 걸어야 했다(인텔 3Q26 이 그래서 빠졌다, 10/30). 켜진 뒤 2분, 그다음 두 시간마다.

    **기본은 꺼짐(11/28 회원님 "과거는 더 뒤지지 말고, 발표 때 업데이트만. 원하는 회사만 찾아오라 하면 그때").**
    11/28 로그: 미국 부문 45곳 중 2 · 일본 부문은 오류로 안 돌았고 고친 뒤엔 대부분 '누계라 못 씀' · 가이던스 점검 78곳 0 ·
    IR 덱 0 — 2시간마다 헛일이었다. 회사를 콕 집어 메우는 명령(replay.txt 의 segfill·jphist·guideaudit·irhist)은 그대로 된다.
    다시 켜려면 Railway 변수 FILL_LOOP=1."""
    if os.environ.get("FILL_LOOP") != "1":
        log("과거 메우기(2시간마다) 꺼짐 — FILL_LOOP=1 이면 켠다")
        return
    time.sleep(120)
    while True:
        if JH.get("want") and len(JH["done"]) < JH["want"] and not any(t.name == "jphist" for t in threading.enumerate()):
            threading.Thread(target=safe, args=(jphist, JH["want"]), daemon=True, name="jphist").start()
        if JH.get("want_rev") and len(JH.get("done_rev") or []) < JH["want_rev"] and not any(t.name == "jphistrev" for t in threading.enumerate()):
            threading.Thread(target=safe, args=(jphist, JH["want_rev"], "2017-01-01", True), daemon=True, name="jphistrev").start()
        safe(segfill, 500)
        safe(audit_fill)                                         # 빌드가 찾은 빈칸(사업부 뒤처짐) — 시총 큰 순으로 다시 읽는다
        safe(segfill_jp, 300)
        safe(guide_audit)
        if not any(t.name == "irhist" for t in threading.enumerate()):   # 본 덱은 건너뛰므로 평소엔 새 덱만 읽는다
            threading.Thread(target=safe, args=(irhist,), daemon=True, name="irhist").start()
        time.sleep(2 * 3600)


def history_loop():
    """사이트가 다시 빌드되면 따라 받는다(최소 HIST_GAP 간격, 늦어도 20분) — 텔레그램 그림이 최신 사이트와 같게."""
    last, t0, dirty = None, time.time(), False
    while True:
        time.sleep(60)
        try:
            v = http_get(SITE + "version.txt?t=" + str(int(time.time())), ua="Mozilla/5.0", timeout=20).strip()
        except Exception:                                        # noqa: BLE001
            v = None
        # 사이트는 2~3분마다 다시 빌드된다(index.html 36MB). 바뀔 때마다 받으면 한 시간에 20번 넘게 36MB 를 풀고
        # 크로미움이 그 페이지를 새로 띄워 Railway 요금이 크게 늘었다(11/27). 바뀌어도 HIST_GAP(기본 10분)은 쉰다.
        dirty = dirty or bool(v and last and v != last)          # 쉬는 동안 바뀐 것은 잊지 않고 쉼이 끝나면 받는다
        gap = time.time() - t0
        if (dirty and gap > HIST_GAP) or gap > 20 * 60:
            safe(H.refresh)
            safe(late_check)
            t0, dirty = time.time(), False
        last = v or last


# ── HTTP ────────────────────────────────────────────────────────────────
def mem_report():
    """프로세스 이름별 메모리(MB) — Railway RAM 이 평균 3.7GB 였는데(11/28) 무엇이 먹는지 몰랐다. /health 에 싣는다."""
    out = collections.Counter()
    for d in Path("/proc").glob("[0-9]*"):
        try:
            st = (d / "status").read_text()
        except OSError:
            continue
        name = re.search(r"^Name:\s*(.+)$", st, re.M)
        rss = re.search(r"^VmRSS:\s*(\d+)", st, re.M)
        if name and rss:
            out[name.group(1).strip()] += int(rss.group(1)) // 1024
    out = dict(out.most_common(8))
    # 컨테이너 전체(cgroup) — anon = 프로그램이 쓰는 것, file = 디스크 파일 캐시. Railway RAM 그래프(1GB)와 python(577MB)이
    # 달랐다(11/30) — 그 차이가 파일 캐시인지 여기서 본다.
    for f in ("/sys/fs/cgroup/memory.stat", "/sys/fs/cgroup/memory/memory.stat"):
        try:
            st = dict(ln.split()[:2] for ln in Path(f).read_text().splitlines() if ln.strip())
        except (OSError, ValueError):
            continue
        for k, name in (("anon", "cg_anon"), ("file", "cg_file"), ("rss", "cg_rss"), ("cache", "cg_cache")):
            if k in st:
                out[name] = int(st[k]) // (1 << 20)
        break
    return out


def mem_detail():
    """진단: 모듈 전역마다 깊은 크기(MB, 대략) 상위 20 + cgroup memory.stat 의 파일 캐시 쪼개기(11/30 — 켜자마자 python 382MB·파일 캐시 260MB 의 정체)."""
    import gc
    seen, out = set(), {}

    def deep(o):
        tot, stack = 0, [o]
        while stack:
            x = stack.pop()
            if id(x) in seen:
                continue
            seen.add(id(x))
            try:
                tot += sys.getsizeof(x)
            except TypeError:
                continue
            if isinstance(x, dict):
                stack.extend(x.keys()); stack.extend(x.values())
            elif isinstance(x, (list, tuple, set, frozenset)):
                stack.extend(x)
            elif isinstance(x, (kv.Packed, kv.Raw, kv.DB)):       # 디스크에 있다
                continue
            elif hasattr(x, "__dict__") and not isinstance(x, type) and not callable(x) and type(x).__module__ not in ("builtins",):
                stack.append(vars(x))
        return tot
    mods = {"app": sys.modules[__name__], "shot": shot, "brief": brief, "pack": pack}
    for mn in ("scrape_fin_jp", "scrape_live_us", "pr_table", "scrape_fin", "scrape_hk", "markets"):
        if mn in sys.modules:
            mods[mn] = sys.modules[mn]
    for mn, m in mods.items():
        for k, v in list(vars(m).items()):
            if k.startswith("__") or isinstance(v, type) or callable(v) or type(v).__name__ == "module":
                continue
            out[mn + "." + k] = deep(v)
    top = dict(sorted(((k, round(v / 1e6, 1)) for k, v in out.items()), key=lambda kv: -kv[1])[:20])
    cg = {}
    for f in ("/sys/fs/cgroup/memory.stat", "/sys/fs/cgroup/memory/memory.stat"):
        try:
            st = dict(ln.split()[:2] for ln in Path(f).read_text().splitlines() if ln.strip())
            cg = {k: int(st[k]) >> 20 for k in ("anon", "file", "active_file", "inactive_file", "file_mapped", "file_dirty", "shmem", "slab", "kernel_stack", "sock") if k in st}
            break
        except (OSError, ValueError):
            continue
    # 파일 캐시가 어떤 파일인지 — fincore(util-linux)로 캐시에 올라온 양이 큰 파일 15개(11/30: file 282MB 가 안 줄었다)
    cached = []
    if not shutil.which("fincore"):                              # 없으면 mincore 를 직접(ctypes) 부른다
        try:
            cached = _mincore_scan([DATA, ROOT, Path.home() / ".cache", Path("/usr/local/lib"), Path("/usr/lib"), Path("/tmp")])
        except Exception:                                        # noqa: BLE001
            cached = []
    else:
        cands = []
        for root in (DATA, ROOT, Path.home() / ".cache", Path("/usr/local/lib"), Path("/usr/lib"), Path("/tmp")):
            try:
                cands += [str(f) for f in root.rglob("*") if f.is_file() and f.stat().st_size >= (256 << 10)]
            except OSError:
                pass
        for i in range(0, len(cands), 400):
            try:
                r = subprocess.run(["fincore", "-b", "-n", "-o", "RES,FILE"] + cands[i:i + 400], capture_output=True, text=True, timeout=60)
            except Exception:                                    # noqa: BLE001
                break
            for ln in r.stdout.splitlines():
                parts = ln.strip().split(None, 1)
                if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) > 0:
                    cached.append((int(parts[0]), parts[1]))
        cached.sort(reverse=True)
    hrs = max(0.01, (time.time() - NET_T0) / 3600)
    net = {k: round(v / 1e6 / hrs * 24, 1) for k, v in NET.most_common(25) if not k.startswith("req ")}
    reqs = {k: round(v / hrs * 24) for k, v in NET.items() if k.startswith("req ")}
    return {"netMBperDay": net, "reqPerDay": dict(sorted(reqs.items(), key=lambda kv: -kv[1])[:12]), "netHours": round(hrs, 1), "keep": keep.STAT,
            "topMB": top, "cgMB": cg, "anonMB": anon_map(), "gcObjects": len(gc.get_objects()), "threads": threading.active_count(),
            "cachedMB": [[round(b / 1e6, 1), f] for b, f in cached[:15]], "cachedTotalMB": round(sum(b for b, _ in cached) / 1e6)}


def _mincore_scan(roots, min_size=256 << 10):
    """파일마다 페이지 캐시에 올라온 바이트 — mmap + mincore(2). fincore 가 없는 이미지용."""
    import ctypes
    import mmap
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    pg = mmap.PAGESIZE
    out = []
    for root in roots:
        try:
            files = [f for f in root.rglob("*") if f.is_file() and f.stat().st_size >= min_size]
        except OSError:
            continue
        for f in files:
            try:
                size = f.stat().st_size
                with open(f, "rb") as fh:
                    mm = mmap.mmap(fh.fileno(), size, access=mmap.ACCESS_COPY)   # ctypes 가 버퍼를 잡으려면 쓰기 가능해야(사본 매핑 — 파일은 안 바뀐다)
                    try:
                        n = (size + pg - 1) // pg
                        vec = (ctypes.c_ubyte * n)()
                        buf = (ctypes.c_char * size).from_buffer(mm)
                        if libc.mincore(ctypes.addressof(buf), size, vec) == 0:
                            res = sum(1 for b in vec if b & 1) * pg
                            if res:
                                out.append((res, str(f)))
                        del buf
                    finally:
                        mm.close()
            except (OSError, ValueError, BufferError, TypeError):
                continue
    return sorted(out, reverse=True)


def malloc_trim():
    """glibc 가 풀어 둔 메모리를 운영체제에 돌려준다. 10분마다 사이트 데이터(수십 MB)를 받아 풀고 버리는데
    glibc 는 그 자리를 쥐고 있어 python 이 하루 새 308→577MB 로 불었다(11/28→30). 받을 때마다 부른다."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:                                            # noqa: BLE001 — glibc 가 아니면 그냥 넘어간다
        pass


def cg_mb(k):
    """서버 전체(cgroup) 메모리의 갈래 하나(MB). 못 읽으면 0."""
    try:
        return next(int(ln.split()[1]) >> 20 for ln in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines() if ln.split()[0] == k)
    except (OSError, StopIteration, ValueError, IndexError):
        return 0


def anon_map():
    """진단: 이 프로그램이 쥔 메모리(anon, MB)가 어디인지 — [heap](작은 조각), mmap(파이썬 객체·큰 덩어리), stack, lib."""
    out, name = collections.Counter(), ""
    try:
        for ln in open("/proc/self/smaps"):
            h = re.match(r"[0-9a-f]+-[0-9a-f]+ \S+ \S+ \S+ \S+\s*(.*)", ln)
            if h:
                name = h[1] if h[1].startswith("[") else "lib" if h[1] else "mmap"
            elif ln.startswith("Anonymous:"):
                out[name] += int(ln.split()[1])
    except OSError:
        pass
    return dict({k: v >> 10 for k, v in out.items() if v > 1024}, blocks=sys.getallocatedblocks(), modules=len(sys.modules))


_IMG = {"t": 0.0, "files": []}                                    # 이미지에 든 큰 파일 목록 — 서버가 도는 동안 안 바뀌니 하루 한 번만 훑는다


def _img_files():
    """이미지에 든 파일 가운데 크로미움·AI 요약·그림이 읽는 큰 것(256KB↑). 작은 것까지 1분마다 훑으면 CPU 요금이 더 든다."""
    if not _IMG["files"] or time.time() - _IMG["t"] > 86400:
        # 글꼴(noto-cjk 90MB)과 그림 조종 프로그램(playwright/driver 의 node)은 그림을 한 번 찍고 나면 캐시에 남았는데 목록에 없었다 —
        # 12/31 22:18 알림 하나 뒤로 아홉 시간 가까이 165MB 가 더 잡혀 있었다(1/2).
        roots = [Path.home() / ".cache" / "ms-playwright", Path("/usr/local/lib"), Path("/usr/lib/node_modules"), Path("/usr/lib/x86_64-linux-gnu"),
                 Path("/usr/share"), Path("/var/cache/fontconfig"), ROOT]
        out = []
        for root in roots:
            for d, _, fs in os.walk(root):
                for f in fs:
                    try:
                        st = os.lstat(os.path.join(d, f))
                        if stat.S_ISREG(st.st_mode) and st.st_size >= 256 << 10:
                            out.append(os.path.join(d, f))
                    except OSError:
                        pass
        _IMG.update(t=time.time(), files=out)
    return _IMG["files"]


def _drop(files):
    for f in files:
        try:
            fd = os.open(f, os.O_RDONLY)
            try:
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            finally:
                os.close(fd)
        except OSError:
            pass


def drop_file_cache():
    """읽고 남은 파일(페이지 캐시)을 놓아준다. Railway 는 파일 캐시도 메모리로 센다 — 11/30 /api/memx: file 157~260MB.
    서버가 알림 기록·장부를 자주 다시 써서 쌓이고, 크로미움·AI 요약(node)을 띄우면 그 프로그램 파일도 남는다.
    파일 내용은 그대로(디스크에 있다), 다음에 읽을 때 디스크에서 다시 읽을 뿐. 지금 돌고 있는 프로그램이 쓰는 부분은 안 내려간다."""
    if not hasattr(os, "posix_fadvise"):
        return
    _drop(_img_files())
    _drop(f for f in DATA.rglob("*") if f.is_file())
    _drop([ROOT / "data" / f for f in H.FILES] + [Path(DB.path + p.replace("/", "-") + ".gz") for p in BIG])   # DB 파일 자체는 여기서 열지 않는다(닫으면 잠금이 풀린다 — kv.py)
    DB.drop_cache()


_GZ = {}                                                         # 주소 -> (몸통 해시, 압축본) — 같은 10MB 를 매번 다시 압축하지 않게


def gz_cached(path, body):
    h = hashlib.md5(body).digest()
    got = _GZ.get(path)
    if got and got[0] == h:
        return got[1]
    z = gzip.compress(body, compresslevel=6)
    _GZ[path] = (h, z)
    return z


# 큰 장부를 통째로 내주는 주소 — 빌드가 몇 분마다 받아 간다. 답은 압축해 임시 파일에 두고, 장부가 바뀌었을 때만 다시 만든다(12/29).
# 전에는 부를 때마다 10MB 글을 새로 만들어 압축하고 버렸다. (바뀜 표, 내용을 조금씩 내는 함수)
BIG = {"/api/jpsegraw": (lambda: JH["seg"]._raw.ver, lambda: JH["seg"].chunks()),        # 옛 결산단신 부문 누계 — numbers 수집기가 segments_jp.json raw 에 합친다
       "/api/jpfinraw": (lambda: JH["fin"]._raw.ver, lambda: JH["fin"].chunks()),        # 옛 결산단신 실적 누계 — 빌드가 1Q18 부터의 분기로 되돌려 잇는다
       "/api/guide": (lambda: (GD.revs(""), GD.own._raw.ver, GU.own._raw.ver, GQ.own._raw.ver, GD.rev._raw.ver),   # 사이트 상세창의 가이던스 변천
                      lambda: kv.chunks({"jp": GD.own, "us": GU.own, "q": GQ.own, "r": GD.rev}))}
_BIG, _BIG_LOCK = {}, threading.Lock()                           # 주소 -> (바뀜 표, ETag, 압축 파일, 풀었을 때 크기)


def big_file(path):
    ver, make = BIG[path]
    with _BIG_LOCK:
        v, got = ver(), _BIG.get(path)
        if got and got[0] == v:
            return got
        f = Path(DB.path + path.replace("/", "-") + ".gz")
        h, n = hashlib.md5(), 0
        with open(f"{f}.tmp", "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", compresslevel=6) as z:
            for b in make():
                h.update(b)
                n += len(b)
                z.write(b)
        os.replace(f"{f}.tmp", f)
        _BIG[path] = got = (v, '"' + h.hexdigest() + '"', f, n)
        return got


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def head(self, code=200, ctype="application/json; charset=utf-8", extra=None):
        if getattr(self, "_buf", None) is not None:              # 몸통을 다 모은 뒤 압축 여부를 정해 보낸다(do_GET)
            self._hdr = (code, ctype, extra)
            return
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):
        """압축해서 보낸다. 빌드가 몇 분마다 /api/jpfinraw·guide(각 10MB)·jpsegraw(12MB)를 받아 가 밖으로 나가는 양이
        한 달 1,096GB · 55달러였다(11/28 Railway Usage). JSON 은 gzip 으로 열에 하나 꼴로 준다. 받는 쪽이 gzip 을 말할 때만."""
        path = urllib.parse.urlparse(self.path).path
        if path == "/stream" or path.startswith("/chart/"):
            return self._get()
        if path in BIG:
            return self._big(path)
        real, self._buf, self._hdr = self.wfile, io.BytesIO(), None
        self.wfile = self._buf
        try:
            self._get()
        finally:
            self.wfile, buf, hdr, self._buf = real, self._buf.getvalue(), self._hdr, None
        if hdr is None:                                          # head() 를 안 거친 응답(send_error 등) — 모은 그대로
            real.write(buf)
            return
        code, ctype, extra = hdr
        extra = dict(extra or {})
        if code == 200 and len(buf) > 2048:                      # 받는 쪽이 같은 사본을 이미 갖고 있으면 몸통 없이 304(12/02 — 빌드가
            tag = '"' + hashlib.md5(buf).hexdigest() + '"'       # 몇 분마다 /api/segko·segs 를 통째로 받아 하루 630MB)
            extra["ETag"] = tag
            if tag in (self.headers.get("If-None-Match") or ""):
                NET["304 " + path] += 1
                code, buf = 304, b""
        if len(buf) > 2048 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            buf = gz_cached(path, buf)
            extra["Content-Encoding"] = "gzip"
        extra["Content-Length"] = str(len(buf))
        extra["Vary"] = "Accept-Encoding"
        NET["serve " + path] += len(buf)
        self.head(code, ctype, extra)
        real.write(buf)

    def _big(self, path):
        _, tag, f, n = big_file(path)
        extra = {"ETag": tag, "Vary": "Accept-Encoding"}
        if tag in (self.headers.get("If-None-Match") or ""):
            NET["304 " + path] += 1
            return self.head(304, extra=dict(extra, **{"Content-Length": "0"}))
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "")
        with open(f, "rb") if gz else gzip.open(f, "rb") as fh:
            size = os.fstat(fh.fileno()).st_size if gz else n
            self.head(200, extra=dict(extra, **{"Content-Length": str(size)}, **({"Content-Encoding": "gzip"} if gz else {})))
            NET["serve " + path] += size
            shutil.copyfileobj(fh, self.wfile, 65536)

    def _get(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/health"):
            self.head()
            self.wfile.write(json.dumps({"ok": True, "events": len(S), "subs": len(TG.subs),
                                         "history": int(time.time() - H.ts),
                                         "volume": os.path.ismount(str(DATA)), "guideRev": [len(getattr(GD, "rev", {})), sum(len(x) for v in getattr(GD, "rev", {}).values() for x in v.values())], "doneRev": len(JH.get("done_rev") or []), "doneIr": len(JH.get("done_ir") or []), "llm": LLM_TEST, "memMB": mem_report()}).encode())
        elif path == "/api/live":
            self.head()
            cut = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
            with S.lock:                                         # 나흘치는 늘 객체로 들고 있다(Store.DAYS)
                evs = [S.live[n] for n in sorted(S.live) if S.live[n].get("detected", "") >= cut]
            self.wfile.write(json.dumps({"ts": now_iso(), "events": evs},
                                        ensure_ascii=False).encode())
        elif path == "/api/test" and os.environ.get("TEST_INJECT"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            ev = base_event("us", qs.get("code", ["MRK"])[0], "test", datetime.now(ET).strftime("%Y-%m-%d %H:%M"),
                            ET, "시험", "https://example.com")
            POOL.submit(safe, finish, ev, {"label": "3Q26", "rev": 18085e6, "opi": 5900e6, "ni": 5065e6, "eps": 1.98})
            self.head()
            self.wfile.write(b'{"ok":true}')
        elif path == "/api/mon":                                 # 방금 읽은 월차 — 3분 루프가 받아 data/monthly_rt_jp.json 으로
            self.head()
            with MONRT_LOCK:
                self.wfile.write(json.dumps({"codes": MONRT}, ensure_ascii=False).encode())
        elif path == "/api/segs":                                # 수집 루프가 받아 data/segments_ai.json 으로
            self.head()
            with SEGAI_LOCK:
                self.wfile.write(json.dumps(dict(SEGAI, _series=SER), ensure_ascii=False).encode())
        elif path == "/api/audit":                               # 가이던스 점검 결과(숫자)
            self.head()
            self.wfile.write(json.dumps(REPORT, ensure_ascii=False).encode())
        elif path == "/api/sent":                                # 그날 보낸·안 보낸 알림 한 줄씩 — ?day=YYYY-MM-DD
            day = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("day") or [datetime.now(KST).strftime("%Y-%m-%d")])[0]
            self.head()
            with S.lock:
                rows = [[e["key"], e.get("name"), e.get("kstTime"), bool(e.get("tg")), e.get("tgWhy"), e.get("t_tg"),
                         bool(e.get("guide")), bool(e.get("guideQ"))] for e in S.last() if e.get("kstDate") == day][::-1]
            self.wfile.write(json.dumps({"day": day, "n": len(rows), "rows": rows}, ensure_ascii=False).encode())
        elif path == "/api/px":                                  # 상세창 주가 차트 — 10년 일별 종가 + 실적 발표일(장전·장중·장후)
            key = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("key") or [""])[0]
            out = px_hit(key) or {}
            # 사이트에 있는 종목만(발표일이 없는 회사도 — 앤트로픽). **SEC 를 부르는 미국 회사는 한 번에 하나** — 한꺼번에 부르면 SEC 줄이 밀려
            # 8-K 감시가 20초까지 늦었다(12/24). 10초 안에 차례가 안 오면 SEC 에 안 묻고 주가만 준다(발표일은 캘린더 줄로).
            if not out and (key in H.rows_by_key or key in H.D.get("fin", {})):
                sec = key.startswith("us:") and PX_WEB.acquire(timeout=10)
                try:
                    out = price_history(key, sec)
                except Exception as e:                           # noqa: BLE001
                    log("주가 차트 실패", key, repr(e)[:100])
                finally:
                    if sec:
                        PX_WEB.release()
            self.head()
            self.wfile.write(json.dumps(out).encode())
        elif path == "/api/co":                                  # 상세창을 열 때 사이트가 바로 묻는다 — 빌드를 기다리지 않게(회원님 10/30)
            key = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("key") or [""])[0]
            mkt, _, code = key.partition(":")
            out = {"q": live_quote(mkt, code), "guide": {}, "fin": [], "noGuide": noguide_text(code) if mkt == "jp" else "",
                   "gq": GQ.get(code) if mkt == "jp" else {}, "gr": GD.revs(code) if mkt == "jp" else {}}
            try:
                if mkt in ("jp", "us"):
                    out["guide"] = {fy: {s: v for s, v in st.items() if s != "실제"}
                                    for fy, st in (GD if mkt == "jp" else GU).get(code).items()}
                if mkt == "jp":
                    out["fin"] = jp_old_points(key)
            except Exception as e:                               # noqa: BLE001
                out["err"] = repr(e)[:100]
            self.head()
            self.wfile.write(json.dumps(out, ensure_ascii=False).encode())
        elif path == "/api/segko":
            self.head()
            self.wfile.write(json.dumps(SEGKO, ensure_ascii=False).encode())
        elif path == "/api/log":                                 # 진단 — 최근 로그 300줄(토큰 같은 비밀은 안 찍는다)
            self.head(ctype="text/plain; charset=utf-8")
            self.wfile.write("\n".join(LOGS).encode())
        elif path == "/api/memx":                                # 진단 — 무엇이 메모리를 먹나(11/30)
            self.head()
            self.wfile.write(json.dumps(mem_detail(), ensure_ascii=False).encode())
        elif path == "/api/stats":
            self.head()
            self.wfile.write(json.dumps(stats(), ensure_ascii=False).encode())
        elif path.startswith("/chart/"):
            f = DATA / "charts" / Path(path).name
            if f.exists() and f.suffix == ".png":
                self.head(ctype="image/png", extra={"Cache-Control": "max-age=86400"})
                self.wfile.write(f.read_bytes())
            else:
                self.head(404)
        elif path == "/stream":
            self.head(ctype="text/event-stream", extra={"Connection": "keep-alive"})
            q = queue.Queue(maxsize=200)
            S.subs.append(q)
            try:
                self.wfile.write(b": hi\n\n")
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=20)
                    except queue.Empty:
                        msg = ": ping\n\n"
                    self.wfile.write(msg.encode())
                    NET["serve /stream"] += len(msg)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                if q in S.subs:
                    S.subs.remove(q)
        else:
            self.head(404)


def stats():
    """소스별 지연(초): 공개 → 감지 → 텔레그램."""
    out = {}
    with S.lock:
        evs = list(S.last(300))
    for e in evs:
        try:
            p = datetime.fromisoformat(e["published"])
            d = datetime.fromisoformat(e["detected"])
            t = datetime.fromisoformat(e["t_tg"]) if e.get("t_tg") else None
        except (KeyError, ValueError):
            continue
        s = out.setdefault(e["mkt"], {"n": 0, "detect": [], "telegram": []})
        s["n"] += 1
        s["detect"].append((d - p).total_seconds())
        if t:
            s["telegram"].append((t - p).total_seconds())
    for s in out.values():
        for k in ("detect", "telegram"):
            v = sorted(s[k])
            s[k] = {"median": v[len(v) // 2], "p90": v[int(len(v) * 0.9)]} if v else None
    return out


LLM_TEST = {"state": "대기"}


def llm_selftest():
    """켤 때 '왜' 요약을 한 번 돌려 본다 — 토큰이 살아 있는지 /health 로 보인다."""
    if not brief.enabled():
        LLM_TEST.update(state="키 없음")
        return
    t0 = time.time()
    r = brief.why("시험회사", "Revenue rose 18% year over year, driven by strong demand for AI data center "
                  "servers in North America and price increases. Operating margin improved due to lower "
                  "component costs. The company raised its full-year revenue outlook.")
    LLM_TEST.update(state="정상" if r else "실패", sec=round(time.time() - t0, 1),
                    via=brief.VIA.get("last") or (f"claude×{len(brief.CC_TOKENS)}" + ("+codex" if brief.CODEX_AUTH else "")), accounts=len(brief.CC_TOKENS), codex=bool(brief.CODEX_AUTH), sample=(r or {}).get("why", [])[:1])


CHART_DAYS = 10                                                  # 사이트 '속보'는 4일치만 보여 준다 — 그보다 오래된 그림은 지운다


def disk_loop():
    """볼륨(/data, 5GB) 정리 — 알림 그림(charts/*.png)이 쌓여 12/02 가득 찼다. 6시간마다 오래된 그림·남은 .tmp 를 지우고 크기를 적는다."""
    while True:
        try:
            cut, gone = time.time() - CHART_DAYS * 86400, 0
            for f in list((DATA / "charts").glob("*.png")) + list(DATA.glob("*.tmp")):
                try:
                    st = f.stat()
                    if st.st_mtime < (cut if f.suffix == ".png" else time.time() - 86400):
                        f.unlink()
                        gone += st.st_size
                except OSError:
                    pass
            top = {}
            for f in DATA.iterdir():
                try:
                    top[f.name] = (sum(x.stat().st_size for x in f.rglob("*") if x.is_file()) if f.is_dir()
                                   else f.stat().st_size)
                except OSError:
                    pass
            du = os.statvfs(DATA)
            log("디스크", f"지움 {gone / 1e6:.0f}MB", f"남음 {du.f_bavail * du.f_frsize / 1e6:.0f}MB",
                " · ".join(f"{k} {v / 1e6:.0f}MB" for k, v in sorted(top.items(), key=lambda x: -x[1])[:8]))
        except Exception:                                        # noqa: BLE001
            log("디스크 정리 실패", traceback.format_exc(limit=2))
        time.sleep(6 * 3600)


FILE_MB = int(os.environ.get("FILE_CACHE_MB", "16"))               # 이만큼까지만 남겨 둔다(1/2, 전에는 60)


def lean_loop():
    """1분마다: 임시 DB(/tmp) 를 읽고 남은 파일 캐시와 풀어 둔 메모리를 돌려준다 — 이력을 받을 때(10분~)만 비우니 그 사이 60MB 가 남아 있었다(12/29).
    한 시간마다 메모리 갈래를 로그에 한 줄 남긴다 — 레일웨이 로그만 보고도 무엇이 늘었는지 알게(1/2)."""
    n = 0
    while True:
        time.sleep(60)
        n += 1
        if n == 3:                                               # 켤 때 읽은 파이썬 모듈(작은 파일 수천 개)은 한 번만
            safe(lambda: _drop(f for r in (Path(os.__file__).parent, ROOT / "realtime") for f in r.rglob("*") if f.is_file()))
        safe(drop_file_cache if cg_mb("file") - cg_mb("file_mapped") > FILE_MB else DB.drop_cache)
        malloc_trim()
        if n % 60 == 5:
            log("메모리(MB)", " · ".join(f"{k} {cg_mb(k)}" for k in ("anon", "file", "file_mapped", "slab")))


def watch_all():
    """이력을 받고 감시를 시작한다. 이력 없이 시작하면 모든 회사가 「시총 모름」으로 적혀 이력이 돌아온 뒤에도 안 나간다(12/24) — 받을 때까지
    미룬다. 늦게 시작해도 켤 때 훑기가 12시간 치를 줍는다."""
    safe(H.refresh)
    while not H.rows_by_key:
        log("사이트 이력이 아직 없다 — 30초 뒤 다시 받고 감시를 시작한다")
        time.sleep(30)
        safe(H.refresh)
    safe(tg_resume)
    for fn in (us_watch, pr_watch, gh_live_watch, pending_loop, jp_watch, hk_watch, history_loop, replay_loop, segko_loop, fill_loop, biz_loop):
        threading.Thread(target=fn, daemon=True, name=fn.__name__).start()
    threading.Timer(180, safe, (rev_catch,)).start()             # 켜자마자는 밀린 알림이 먼저다


def main():
    import signal
    signal.signal(signal.SIGTERM, on_term)
    log("시작 — 판", os.environ.get("RAILWAY_GIT_COMMIT_SHA", "")[:7], "· 텔레그램", "켜짐" if TG_TOKEN else "꺼짐(TG_BOT_TOKEN 없음)", "· 구독", len(TG.subs))
    shot.start(lambda: (H.page(), dict(H.D, rows=H.rows_by_key)))
    for fn in (TG.poll, llm_selftest, disk_loop, lean_loop, watch_all):     # 감시는 watch_all 이 — /health 는 이력을 기다리지 않고 바로 답한다
        threading.Thread(target=fn, daemon=True, name=fn.__name__).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
