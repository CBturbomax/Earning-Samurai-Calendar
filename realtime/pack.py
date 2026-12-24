"""사이트 payload 를 회사별 JSON 조각으로 들고 있기 — 서버 메모리 850MB → 수십 MB.

서버는 사이트 payload(약 32MB JSON)를 통째로 파이썬 객체로 풀어 늘 들고 있었다. 11/28 실측 python 850MB,
Railway RAM 은 GB·월 10달러. 회사별 묶음(fin·seg·ann·geo…, 열쇠가 'us:'·'jp:'·'hk:')은 회사 하나씩 JSON 바이트로
두고 그 회사가 필요할 때만 푼다(Packed). 풀기는 자식 프로세스에서 한다 — 파이썬은 잘게 쪼갠 객체 수백 MB 를
풀어도 OS 에 잘 돌려주지 않는다. 자식이 끝나면 그 메모리는 통째로 돌아간다.

되돌리기: Railway 변수 PACK_D=0 → 예전처럼 통째로 푼다(app.History.refresh).
"""
import json
import pickle
import re
import sys
from collections.abc import Mapping

_MKT = re.compile(r"^(us|jp|hk|kr|eu):")
TAG = '<script id="payload" type="application/json">'


class Packed(Mapping):
    """읽기 전용 {종목: 값}. 값은 꺼낼 때마다 JSON 바이트에서 새로 푼다 — 꺼낸 것을 고쳐도 원본은 그대로."""

    __slots__ = ("_raw",)

    def __init__(self, raw):
        self._raw = raw

    def __getitem__(self, k):
        return json.loads(self._raw[k])

    def get(self, k, default=None):
        b = self._raw.get(k)
        return default if b is None else json.loads(b)

    def __contains__(self, k):
        return k in self._raw

    def __iter__(self):
        return iter(self._raw)

    def __len__(self):
        return len(self._raw)

    def keys(self):
        return self._raw.keys()


class PackedRW(Packed):
    """고쳐 쓸 수 있는 조각 — 옛 결산단신 누계(JH fin·seg)처럼 회사 하나씩 덧붙이는 것. 통째 JSON 은 풀지 않고 이어 붙인다."""

    __slots__ = ()

    def __setitem__(self, k, v):
        self._raw[k] = _enc(v)

    def merge(self, k, upd):
        cur = self.get(k) or {}
        cur.update(upd)
        self[k] = cur

    def to_json(self):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + b.decode("utf-8") for k, b in self._raw.items()) + "}"


def _enc(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode()


def dump_json(d):
    """조각이 섞인 dict -> JSON 글. 조각은 풀지 않고 그대로 이어 붙인다."""
    parts = []
    for k, v in d.items():
        parts.append(json.dumps(k, ensure_ascii=False) + ":" + (v.to_json() if isinstance(v, PackedRW) else json.dumps(v, ensure_ascii=False)))
    return "{" + ",".join(parts) + "}"


def load_file_child(path):
    """{열쇠: 값} JSON 파일 -> {열쇠: 바이트} (가이던스 장부 guide_jp·guide_us·guide_q·guide_rev_jp)"""
    return {k: _enc(v) for k, v in json.loads(open(path, encoding="utf-8").read()).items()}


def load_jh_child(path):
    """jphist.json -> {"rest": 나머지, "fin": {종목: 바이트}, "seg": {...}}"""
    d = json.loads(open(path, encoding="utf-8").read())
    out = {"rest": {k: v for k, v in d.items() if k not in ("fin", "seg")}}
    for k in ("fin", "seg"):
        out[k] = {key: _enc(x) for key, x in (d.get(k) or {}).items()}
    return out


def load_jh(blob):
    d = pickle.loads(blob)
    jh = dict(d["rest"])
    jh["fin"], jh["seg"] = PackedRW(d["fin"]), PackedRW(d["seg"])
    return jh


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


def pack_payload(text, get=None):
    """index.html 글 -> {"plain": 작은 것 그대로, "packed": {이름: {종목: JSON 바이트}}}"""
    D = load_payload(text, get)
    plain, packed = {}, {}
    for k, v in D.items():
        if packable(v):
            packed[k] = {key: _enc(x) for key, x in v.items()}
        else:
            plain[k] = v
    return {"plain": plain, "packed": packed, "order": list(D)}


def _h(b):
    import hashlib
    return hashlib.md5(b).digest()[:8]


def pack_diff(text, old, get=None):
    """바뀐 것만 돌려준다(12/02). old = {"p": {이름: {종목: 지문}}, "q": {이름: 지문}} — 부모가 지금 가진 것의 지문.
    10분마다 수만 개 조각을 통째로 새로 받아 부모 메모리에 빈자리가 쌓였다(314→482MB). 이제 바뀐 종목만 보내고,
    종목 차례가 그대로면 차례도 안 보낸다(부모는 예전 열쇠·조각을 그대로 쓴다)."""
    D = load_payload(text, get)
    op, oq = old.get("p") or {}, old.get("q") or {}
    out = {"order": list(D), "plain": {}, "same": [], "packed": {}}
    for k, v in D.items():
        if packable(v):
            om = op.get(k) or {}
            chg, hs = {}, {}
            for key, x in v.items():
                b = _enc(x)
                h = _h(b)
                if om.get(key) != h:
                    chg[key], hs[key] = b, h
            keys = None if list(om) == list(v) else list(v)
            out["packed"][k] = {"keys": keys, "chg": chg, "h": hs}
        else:
            h = _h(_enc(v))
            if oq.get(k) == h:
                out["same"].append(k)
            else:
                out["plain"][k] = {"v": v, "h": h}
    return out


def apply_diff(blob, oldD, oldH):
    """pack_diff 결과 + 지금 가진 것 -> (새 D, 새 지문). 안 바뀐 조각·열쇠·작은 묶음은 예전 객체를 그대로 쓴다."""
    d = pickle.loads(blob)
    D, H = {}, {"p": {}, "q": {}}
    op, oq = oldH.get("p") or {}, oldH.get("q") or {}
    for k in d["order"]:
        if k in d["packed"]:
            info = d["packed"][k]
            o = oldD.get(k)
            oraw = o._raw if isinstance(o, Packed) else {}
            om = op.get(k) or {}
            keys = info["keys"] if info["keys"] is not None else list(om)
            chg, hs = info["chg"], info["h"]
            D[k] = Packed({kk: chg[kk] if kk in chg else oraw[kk] for kk in keys})
            H["p"][k] = {kk: hs[kk] if kk in hs else om[kk] for kk in keys}
        elif k in d["plain"]:
            D[k] = d["plain"][k]["v"]
            H["q"][k] = d["plain"][k]["h"]
        else:                                                    # same
            D[k] = oldD[k]
            H["q"][k] = oq[k]
    return D, H


def unpickle(blob):
    d = pickle.loads(blob)
    return {k: Packed(d["packed"][k]) if k in d["packed"] else d["plain"][k] for k in d["order"]}   # 원래 차례 그대로


if __name__ == "__main__":                                      # 자식 프로세스 — 결과를 표준출력에 pickle 로
    if sys.argv[1:2] == ["jh"]:                                  # pack.py jh <jphist.json>
        sys.stdout.buffer.write(pickle.dumps(load_jh_child(sys.argv[2]), protocol=4))
    elif sys.argv[1:2] == ["stocks"]:                            # pack.py stocks <financials.json> — "stocks" 만 종목별로
        d = json.loads(open(sys.argv[2], encoding="utf-8").read()).get("stocks") or {}
        sys.stdout.buffer.write(pickle.dumps({k: _enc(v) for k, v in d.items()}, protocol=4))
    elif sys.argv[1:2] == ["file"]:                              # pack.py file <장부.json>
        sys.stdout.buffer.write(pickle.dumps(load_file_child(sys.argv[2]), protocol=4))
    elif sys.argv[1:2] == ["diff"]:                              # pack.py diff [사이트 주소] · 표준입력: [8바이트 길이][지문 pickle][index.html]
        raw = sys.stdin.buffer.read()
        n = int.from_bytes(raw[:8], "big")
        old = pickle.loads(raw[8:8 + n]) if n else {}
        sys.stdout.buffer.write(pickle.dumps(pack_diff(raw[8 + n:].decode("utf-8"), old,
                                                       getter(sys.argv[2]) if len(sys.argv) > 2 else None), protocol=4))
    else:                                                        # 표준입력 index.html
        sys.stdout.buffer.write(pickle.dumps(pack_payload(sys.stdin.buffer.read().decode("utf-8")), protocol=4))
