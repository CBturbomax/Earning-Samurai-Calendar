"""keep.py — 몇 초마다 두드리는 곳은 연결을 이어 쓴다(12/29).

urllib 은 부를 때마다 새로 연결하고, 그때마다 인증서 묶음까지 새로 읽는다. 공시 창구를 하루 9만 번 넘게 두드리는 이 서버에서는
그것이 CPU 의 절반이고, 밖으로 나가는 양(요금)도 두 배였다. 자주 가는 곳(HOSTS)의 GET 만 여기서 처리하고 나머지는 urllib 그대로다.
답의 모양(read·headers·status·HTTPError)은 urllib 과 같다. 이어 쓰던 연결이 끊겼으면 곧바로 새 연결로 다시 한다.
"""
import http.client
import io
import select
import threading
import time
import urllib.error
import urllib.request
import urllib.response

HOSTS = {"www.sec.gov", "data.sec.gov", "feeds.finance.yahoo.com", "www.release.tdnet.info", "www1.hkexnews.hk", "www.prnewswire.com",
         "www.globenewswire.com", "raw.githubusercontent.com", "api.github.com"}
IDLE, PER_HOST, FIRST = 45, 4, 10                                # 놀린 지 이만큼(초) 지난 연결은 버린다 · 곳마다 놀려 둘 수 · 이어 쓴 연결의 답을 기다릴 시간
_pool, _lock = {}, threading.Lock()                              # 곳 -> [(연결, 마지막에 쓴 때)]
STAT = {"new": 0, "reuse": 0, "stale": 0}

try:
    CTX = http.client._create_https_context(http.client.HTTPSConnection._http_vsn)   # urllib 이 매번 새로 만드는 것과 같은 것을 한 번만
except AttributeError:
    import ssl
    CTX = ssl.create_default_context()
urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX)))


def _take(host):
    """놀고 있는 연결 하나. 오래됐거나 저쪽이 끊은 것은 버린다."""
    while True:
        with _lock:
            lst = _pool.get(host)
            if not lst:
                return None
            c, t = lst.pop()
        try:
            if time.time() - t < IDLE and c.sock and not select.select([c.sock], [], [], 0)[0]:
                return c
        except (OSError, ValueError):
            pass
        STAT["stale"] += 1
        c.close()


def _give(host, c):
    with _lock:
        lst = _pool.setdefault(host, [])
        if len(lst) < PER_HOST:
            lst.append((c, time.time()))
            return
    c.close()


def _ask(c, req, hd):
    c.request("GET", req.selector, headers=hd)
    return c.getresponse()


def wrap(raw):
    """raw: 원래 urlopen. 이어 쓸 수 없는 것은 그대로 넘긴다."""
    proxies = urllib.request.getproxies()

    def urlopen(req, data=None, timeout=20, **k):
        r0 = req if isinstance(req, urllib.request.Request) else urllib.request.Request(req)
        if data is not None or k or r0.data is not None or r0.get_method() != "GET" or r0.type != "https" or r0.host not in HOSTS or proxies.get("https"):
            return raw(req, *([] if data is None else [data]), timeout=timeout, **k)
        hd = dict(r0.unredirected_hdrs)
        hd.update({a: b for a, b in r0.headers.items() if a not in hd})
        hd = {a.title(): b for a, b in hd.items()}
        hd.setdefault("User-Agent", "Python-urllib/3.12")
        host, c, res = r0.host, _take(r0.host), None
        if c:
            try:
                c.sock.settimeout(min(timeout, FIRST))
                res = _ask(c, r0, hd)
                STAT["reuse"] += 1
            except (OSError, http.client.HTTPException):         # 그새 끊겼다 — 새 연결로
                STAT["stale"] += 1
                c.close()
        if res is None:
            c = http.client.HTTPSConnection(host, timeout=timeout, context=CTX)
            STAT["new"] += 1
            try:
                c.request("GET", r0.selector, headers=hd)
            except OSError as e:
                c.close()
                raise urllib.error.URLError(e)
            try:
                res = c.getresponse()
            except BaseException:
                c.close()
                raise
        try:
            if c.sock:
                c.sock.settimeout(timeout)
            body = res.read()
        except BaseException:
            c.close()
            raise
        if res.will_close:
            c.close()
        else:
            _give(host, c)
        if res.status in (301, 302, 303, 307, 308):
            return raw(r0, timeout=timeout)                      # 딴 데로 보내면 urllib 이 따라가게
        if not 200 <= res.status < 300:
            raise urllib.error.HTTPError(r0.full_url, res.status, res.reason, res.headers, io.BytesIO(body))
        out = urllib.response.addinfourl(io.BytesIO(body), res.headers, r0.full_url, res.status)
        out.msg = out.reason = res.reason
        return out
    return urlopen
