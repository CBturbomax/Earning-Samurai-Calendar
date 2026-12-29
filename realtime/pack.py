"""사이트 payload(data/co 조각 포함)를 읽어 되돌리기 + 실시간 서버의 자식 프로세스.

서버는 사이트 자료·장부를 회사별 조각으로 디스크(kv.py)에 두고 그 회사가 필요할 때만 꺼낸다(11/28 메모리 850MB → 12/29 수십 MB).
큰 JSON 을 푸는 일은 여기 맨 아래의 자식 프로세스가 한다 — 파이썬은 잘게 쪼갠 객체 수백 MB 를 풀어도 OS 에 잘 돌려주지 않는데,
자식이 끝나면 그 메모리는 통째로 돌아간다.
"""
import json
import pickle
import re
import sys

_MKT = re.compile(r"^(us|jp|hk|kr|eu):")
TAG = '<script id="payload" type="application/json">'


def _enc(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode()


# ── 가벼운 페이지(12/24) ────────────────────────────────────────────────
# index.html 에는 캘린더·검색에 쓰는 것과 "lz" 만 실리고, 회사별 자료(fin·seg·geo·…)는 data/co/<번호>.json 조각에 있다
# (만드는 곳은 lite_page.py, 까닭은 docs/notes/screen.md 「빨리 열기」). 아래는 그것을 예전 통짜 payload 와 똑같이 되돌린다.
# 통짜로 실린 옛 페이지(lz 없음)는 그대로 돌려준다 — 어느 쪽이 올라와 있어도 읽힌다.
def lz_no(key, n):
    """종목 열쇠 -> 조각 번호. 화면 코드(build.py 의 lzNo)와 같은 셈이다."""
    h = 0
    for c in key:
        h = (h * 31 + ord(c)) % 65521
    return h % n


def lz_name(i):
    return f"data/co/{i:02x}.json"


def rows_of(z):
    """rowz(회사 표 + 칸별 배열) -> 캘린더 줄 목록."""
    n = len(z["ref"])
    out = []
    cols = [None if c is None else [c["u"][x] for x in c["i"]] if isinstance(c, dict) else c for c in z["r"]]
    pos = [(j, cols[j]) for j in range(len(cols)) if cols[j] is not None]
    for i in range(n):
        r = [None] * len(cols)
        for j, c in pos:
            r[j] = c[i]
        w = z["ref"][i]
        for j, c in zip(z["k"], z["co"]):
            r[j] = c[w]
        out.append(r)
    return out


def payload_json(text):
    i = text.index(TAG)
    i = text.index(">", i) + 1
    return json.loads(text[i:text.index("</script>", i)])


def unlite(D, get, keys=None):
    """가벼운 payload + 조각 -> 통짜 payload. get(경로) 는 조각의 글을 돌려준다. keys 를 주면 그 종목의 조각만 받는다."""
    z = D.get("lz")
    if not z:
        return D
    n = len(z["v"])
    want = range(n) if keys is None else sorted({lz_no(k, n) for k in keys})
    if len(want) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            parts = list(ex.map(lambda i: get(f"{lz_name(i)}?v={z['v'][i]}"), want))
    else:
        parts = [get(f"{lz_name(i)}?v={z['v'][i]}") for i in want]
    per = {x: {} for x in z["per"]}
    for t in parts:
        for k, o in json.loads(t).items():
            for x, v in o.items():
                per[x][k] = v
    out = {}
    for k in z["ks"]:                                            # 예전 차례 그대로
        out[k] = rows_of(D["rowz"]) if k == "rows" and "rowz" in D else per[k] if k in per else D[k]
    return out


def load_payload(text, get=None, keys=None):
    """index.html 글 -> 통짜 payload(dict). 가벼운 판이면 get 으로 조각을 받아 합친다."""
    return unlite(payload_json(text), get, keys)


def dir_get(root):
    """저장소 폴더에서 조각 읽기."""
    from pathlib import Path
    return lambda p: (Path(root) / p.split("?")[0]).read_text(encoding="utf-8")


def url_get(base):
    """사이트 주소에서 조각 받기. 한 번 삐끗하면 두 번 더."""
    import gzip
    import time
    import urllib.request

    def get(p):
        for i in range(3):
            try:
                req = urllib.request.Request(base + p, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    b = r.read()
                    return (gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b).decode("utf-8")
            except Exception:                                    # noqa: BLE001
                if i == 2:
                    raise
                time.sleep(1 + i)
    return get


def getter(where):
    """사이트 주소(http…)면 받아 오고, 폴더면 거기서 읽는다."""
    return url_get(where) if str(where).startswith("http") else dir_get(where)


def load_site(root):
    """저장소 사본의 index.html(+ data/co/) -> 통짜 payload. 수집기(ai_names·scrape_px·name_moves)가 쓴다."""
    from pathlib import Path
    return load_payload((Path(root) / "index.html").read_text(encoding="utf-8"), dir_get(root))


def packable(v):
    return isinstance(v, dict) and len(v) > 50 and all(_MKT.match(str(x)) for x in list(v)[:50])


# ── 실시간 서버의 자식 프로세스 ─────────────────────────────────────────
# 결과는 디스크(kv.py)에 바로 적고, 본 프로그램에는 작은 것만 표준출력(pickle)으로 돌려준다.
def _get(url, ua="Mozilla/5.0", timeout=120, etag=None, net=None):
    """-> (바이트, ETag). 304 면 (None, etag). net 에 받은 양을 적는다(본 프로그램의 /api/memx 셈에 더해진다)."""
    import urllib.error
    import urllib.parse
    import urllib.request
    hd = {"User-Agent": ua, "Accept-Encoding": "identity"}
    if etag:
        hd["If-None-Match"] = etag
    host = urllib.parse.urlparse(url).hostname or "?"
    if net is not None:
        net["req " + host] = net.get("req " + host, 0) + 1
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=hd), timeout=timeout) as r:
            b, et = r.read(), r.headers.get("ETag")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, etag
        raise
    if net is not None:
        net["in " + host] = net.get("in " + host, 0) + len(b)
    return b, et


def split_html(t):
    """index.html -> (앞, 뒤). 가운데 payload 는 버리고 화면 틀(약 400KB)만."""
    i = t.index(TAG)
    i = t.index(">", i) + 1
    return t[:i], t[t.index("</script>", i):]


def read_site(c, where, net):
    """사이트를 받아 바뀐 것만 고른다. -> (적을 것 [(묶음, {열쇠: (차례, 바이트)}, 지울 범위)], 차례, 작은 것 그대로, 조각 번호표, 화면 틀)
    회사별 조각(data/co/)은 **번호표(v)가 바뀐 것만** 받는다 — 안 바뀐 조각은 지난번에 적은 그대로다."""
    import time
    import kv
    if where.startswith("http"):
        text = _get(where + "index.html?t=" + str(int(time.time())), timeout=90, net=net)[0].decode("utf-8", "replace")
    else:
        text = dir_get(where)("index.html")
    P, page = payload_json(text), split_html(text)
    del text
    z, put, plain = P.get("lz"), [], {}
    if z:
        N, seen = len(z["v"]), kv.meta(c, "lz")
        if not seen or len(seen["v"]) != N or seen["per"] != z["per"]:
            seen = None
        want = [i for i in range(N) if not seen or seen["v"][i] != z["v"][i]]
        get, per = getter(where), {x: {} for x in z["per"]}
        if want:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(8) as ex:
                for i, t in zip(want, ex.map(lambda i: get(f"{lz_name(i)}?v={z['v'][i]}"), want)):
                    if net is not None:
                        net["in co"] = net.get("in co", 0) + len(t)
                    for j, (k, o) in enumerate(json.loads(t).items()):
                        for x, v in o.items():
                            per[x][k] = (i * 1000000 + j, _enc(v))
        ws = set(want)
        put = [(x, per[x], (lambda k: lz_no(k, N) in ws) if seen else None) for x in z["per"]]
        order, rows, lz = z["ks"], rows_of(P["rowz"]) if "rowz" in P else P.get("rows"), {"v": z["v"], "per": z["per"]}
    else:
        order, rows, lz = list(P), P.get("rows"), None
    names = {x for x, _, _ in put}
    by = {}
    for r in rows or []:                                         # 캘린더 줄은 회사별로 묶어 둔다
        by.setdefault(f"{r[9]}:{r[1]}", []).append(r)
    put.append(("rows", {k: (i, _enc(v)) for i, (k, v) in enumerate(by.items())}, None))
    for k in order:
        if k in names or k == "rows":
            continue
        v = P[k]
        if packable(v) or k == "monthlyNum" and isinstance(v, dict):
            put.append((k, {str(key): (i, _enc(x)) for i, (key, x) in enumerate(v.items())}, None))
        else:
            plain[k] = v
    return put, order, plain, lz, page


FILE_GROUPS = {"financials.json": (("FIN", "stocks"),), "caps.json": (("IND", "industries"), ("SECT", "sectors")),
               "segments_jp.json": (("SEGRAW", "raw"),)}         # 서버가 회사 하나씩 찾아보는 파일은 풀어서 묶음으로도 둔다
SEED = "guidance_hist_jp.json"


def child_refresh(db, where, root, raw, files):
    """서버의 '이력 새로 받기' 한 판 — 사이트와 저장소 data/ 파일들을 받아 바뀐 것만 적는다."""
    import os
    from pathlib import Path
    import kv
    c, net, log, out = kv.connect(db, 2048), {}, [], {"D": None, "changed": []}
    try:
        put, order, plain, lz, page = read_site(c, where, net)
        first = not kv.meta(c, "site")
        c.execute("BEGIN IMMEDIATE")
        mon = {}
        for g, new, scope in put:
            ch = kv.sync(c, "D:" + g, new, scope)
            if g == "monthlyNum" and not first:                  # 새 달이 나왔나 견주려면 바뀐 회사의 옛 값이 필요하다(site_mon_alerts)
                mon = {k: json.loads(b) if b else None for k, b in ch.items()}
        kv.sync(c, "page", {"head": (0, page[0].encode("utf-8")), "tail": (1, page[1].encode("utf-8"))})
        kv.set_meta(c, "lz", lz)
        kv.set_meta(c, "site", 1)
        c.execute("COMMIT")
        out["D"] = {"order": order, "plain": plain, "packed": [g for g, _, _ in put], "mon": None if first else mon}
        del put, page
    except Exception as e:                                       # noqa: BLE001
        if c.in_transaction:
            c.execute("ROLLBACK")
        log.append(("이력: 사이트 payload 실패", repr(e)[:300]))
    data = Path(root) / "data"
    for fn in files:
        try:
            b = None
            if raw:
                b, et = _get(raw + fn, etag=kv.meta(c, "etag:" + fn) if (data / fn).exists() else None, net=net)
            if b is not None:
                j = json.loads(b)
                # 통째로 갈아끼운다(11/13 나카니시 7716: 이 파일을 쓰는 도중에 결산단신 처리 쪽이 읽어 '앞 분기 없음'이 됐고,
                # 3분기 숫자를 못 만들어 속보가 보류됐다). 임시 파일에 쓰고 이름을 바꾸면 읽는 쪽은 늘 온전한 파일을 본다.
                tmp = data / (fn + ".part")
                tmp.write_bytes(b)
                os.replace(tmp, data / fn)
                if et:
                    kv.set_meta(c, "etag:" + fn, et)
                out["changed"].append(fn)
            elif (fn in FILE_GROUPS or fn == SEED) and not kv.meta(c, "file:" + fn):   # 켤 때 못 받았으면 이미지에 든 것으로
                j = json.loads((data / fn).read_bytes())
            else:
                continue
            for g, k in FILE_GROUPS.get(fn, ()) if fn != SEED else ((fn, None),):
                d = j.get(k) or {} if k else j
                c.execute("BEGIN IMMEDIATE")
                kv.sync(c, g, {key: (i, _enc(v)) for i, (key, v) in enumerate(d.items())})
                kv.set_meta(c, "file:" + fn, 1)
                c.execute("COMMIT")
            del j, b
        except Exception as e:                                   # noqa: BLE001
            if c.in_transaction:
                c.execute("ROLLBACK")
            log.append(("이력:", fn, "실패", repr(e)[:200]))
    try:                                                         # 미국 회사의 stockanalysis 분기(scrape_live_us.sec_prior 가 쓴다) — 미국·분기·달러만
        if {"financials_intl.json", "financials_intl_new.json"} & set(out["changed"]) or not kv.meta(c, "file:INTL"):
            sys.path.insert(0, str(root))
            from scrape_fin_intl import stocks_of
            pts = {k[3:]: r["points"] for k, r in stocks_of(data / "financials_intl.json").items()
                   if k[:3] == "us:" and r.get("points") and r.get("freq") == "Q" and (r.get("cur") or "USD") == "USD"}
            c.execute("BEGIN IMMEDIATE")
            kv.sync(c, "INTL", {k: (i, _enc(v)) for i, (k, v) in enumerate(pts.items())})
            kv.set_meta(c, "file:INTL", 1)
            c.execute("COMMIT")
    except Exception as e:                                       # noqa: BLE001
        if c.in_transaction:
            c.execute("ROLLBACK")
        log.append(("이력: 해외 분기 묶음 실패", repr(e)[:200]))
    kv.done(c)
    return dict(out, log=log, net=net)


def child_map(db, path, g):
    """{열쇠: 값} JSON 장부 -> 묶음 g"""
    import kv
    c = kv.connect(db, 2048)
    d = json.loads(open(path, encoding="utf-8").read())
    c.execute("BEGIN IMMEDIATE")
    kv.sync(c, g, {k: (i, _enc(v)) for i, (k, v) in enumerate(d.items())})
    c.execute("COMMIT")
    kv.done(c)
    return len(d)


def child_events(db, path):
    """events.json -> ev 표. 한 줄 = 알림 하나(파일에 적는 모양 그대로의 글). 돌려주는 것은 [(차례, 번호, 감지한 때)]"""
    import kv
    c, out = kv.connect(db, 2048), []
    c.execute("BEGIN IMMEDIATE")
    for n, e in enumerate(json.loads(open(path, encoding="utf-8").read())):
        kv.pre_id(e)
        c.execute("INSERT INTO ev(n, id, key, v) VALUES(?, ?, ?, ?)", (n, e["id"], e.get("key"), json.dumps(e, ensure_ascii=False).encode()))
        out.append((n, e["id"], e.get("detected") or ""))
    c.execute("COMMIT")
    kv.done(c)
    return out


def child_jh(db, path):
    """jphist.json -> 묶음 JH:fin · JH:seg, 나머지는 돌려준다"""
    import kv
    c = kv.connect(db, 2048)
    d = json.loads(open(path, encoding="utf-8").read())
    c.execute("BEGIN IMMEDIATE")
    for g in ("fin", "seg"):
        kv.sync(c, "JH:" + g, {k: (i, _enc(v)) for i, (k, v) in enumerate((d.get(g) or {}).items())})
    c.execute("COMMIT")
    kv.done(c)
    return {k: v for k, v in d.items() if k not in ("fin", "seg")}


if __name__ == "__main__":                                      # 자식 프로세스 — 결과를 표준출력에 pickle 로
    w, a = sys.argv[1], sys.argv[2:]
    if w == "refresh":                                           # refresh <db> <사이트 주소나 폴더> <저장소 폴더> <raw 주소 또는 ''> <파일…>
        r = child_refresh(a[0], a[1], a[2], a[3], a[4:])
    elif w == "map":                                             # map <db> <장부.json> <묶음>
        r = child_map(*a)
    elif w == "events":                                          # events <db> <events.json>
        r = child_events(*a)
    elif w == "jh":                                              # jh <db> <jphist.json>
        r = child_jh(*a)
    sys.stdout.buffer.write(pickle.dumps(r, protocol=4))
