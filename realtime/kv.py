"""kv.py — 회사별 자료를 메모리 대신 디스크(임시 SQLite)에 두기(12/29).

서버는 사이트 자료·옛 결산 누계·가이던스 장부를 JSON 조각으로 메모리에 들고 있었다. 한 번에 보는 것은 회사 하나인데
150MB 넘게 하루 종일 쥐고 있어 그만큼 Railway 요금이 붙었다. 이제 조각은 /tmp 의 파일 하나에 있고, 볼 때 그 회사만 꺼낸다(0.1ms 안팎).

- 이 파일은 **임시다.** 켤 때 새로 만든다. 남겨야 하는 장부는 지금처럼 볼륨(/data)의 JSON 이 원본이다.
- 큰 JSON 을 푸는 일은 자식 프로세스(pack.py)가 하고, 바뀐 조각만 여기에 적는다. 본 프로그램은 푼 적이 없으니 부풀지 않는다.
- 읽는 줄과 쓰는 줄을 나눴다(WAL). 자식이 적는 동안에도 읽기는 안 막힌다.
"""
import json
import os
import sqlite3
import threading
from collections.abc import Mapping, MutableMapping
from pathlib import PurePosixPath

SCHEMA = """CREATE TABLE IF NOT EXISTS kv(id INTEGER PRIMARY KEY, g TEXT NOT NULL, k TEXT NOT NULL, n INTEGER NOT NULL, h BLOB, v BLOB NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS kv_k ON kv(g, k);
CREATE INDEX IF NOT EXISTS kv_n ON kv(g, n, id);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS ev(n INTEGER PRIMARY KEY, id TEXT, key TEXT, v BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS ev_key ON ev(key, n);"""


def enc(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode()


def connect(path, cache_kb=256):
    c = sqlite3.connect(path, timeout=120, isolation_level=None, check_same_thread=False)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=OFF")                          # 임시 파일이다 — 꺼지면 어차피 새로 만든다
    c.execute(f"PRAGMA cache_size=-{cache_kb}")
    c.execute("PRAGMA journal_size_limit=1048576")
    return c


class DB:
    def __init__(self, path):
        for x in (path, path + "-wal", path + "-shm"):
            try:
                os.unlink(x)
            except OSError:
                pass
        self.path = path
        w = connect(path)
        w.executescript(SCHEMA)
        self._w, self._r = w, connect(path)
        self._wl, self._rl = threading.RLock(), threading.Lock()
        # 이 파일의 fd 를 하나라도 닫으면 SQLite 의 잠금이 풀린다 — 캐시를 내릴 때 쓸 것을 하나씩 열어 두고 닫지 않는다
        self._fd = [os.open(p, os.O_RDONLY) for p in (path, path + "-wal") if os.path.exists(p)]

    def q(self, sql, args=()):
        with self._rl:
            return self._r.execute(sql, args).fetchall()

    def w(self, sql, args=()):
        with self._wl:
            return self._w.execute(sql, args).rowcount

    def many(self, sql, rows):
        with self._wl:
            self._w.execute("BEGIN IMMEDIATE")
            try:
                self._w.executemany(sql, rows)
                self._w.execute("COMMIT")
            except BaseException:
                self._w.execute("ROLLBACK")
                raise

    def drop_cache(self):
        """디스크 캐시에서 내린다 — Railway 는 그것도 메모리로 센다. 아직 안 적힌 것은 못 내리므로 먼저 적는다."""
        for fd in self._fd:
            try:
                os.fdatasync(fd)
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            except (OSError, AttributeError):
                pass


class Raw(MutableMapping):
    """{열쇠: JSON 바이트} 한 묶음. ver 는 고칠 때마다 오른다(받아 간 사본이 아직 맞는지 볼 때)."""

    def __init__(self, db, g):
        self.db, self.g, self.ver = db, g, 0

    def __getitem__(self, k):
        r = self.db.q("SELECT v FROM kv WHERE g=? AND k=?", (self.g, k))
        if not r:
            raise KeyError(k)
        return r[0][0]

    def get(self, k, default=None):
        r = self.db.q("SELECT v FROM kv WHERE g=? AND k=?", (self.g, k))
        return r[0][0] if r else default

    def __contains__(self, k):
        return bool(self.db.q("SELECT 1 FROM kv WHERE g=? AND k=?", (self.g, k)))

    def __len__(self):
        return self.db.q("SELECT count(*) FROM kv WHERE g=?", (self.g,))[0][0]

    def __iter__(self):
        return iter([r[0] for r in self.db.q("SELECT k FROM kv WHERE g=? ORDER BY n, id", (self.g,))])

    def __setitem__(self, k, v):
        with self.db._wl:
            if not self.db.w("UPDATE kv SET v=?, h=NULL WHERE g=? AND k=?", (v, self.g, k)):
                self.db.w("INSERT INTO kv(g, k, n, v) SELECT ?, ?, coalesce(max(n), 0) + 1, ? FROM kv WHERE g=?", (self.g, k, v, self.g))
            self.ver += 1

    def __delitem__(self, k):
        with self.db._wl:
            if not self.db.w("DELETE FROM kv WHERE g=? AND k=?", (self.g, k)):
                raise KeyError(k)
            self.ver += 1

    def items(self):
        """차례대로 200개씩 — 통째로 메모리에 올리지 않는다. 도는 사이에 바뀌면 바뀐 것이 나올 수 있다."""
        n, i = -1, 0
        while True:
            rows = self.db.q("SELECT n, id, k, v FROM kv WHERE g=? AND (n, id) > (?, ?) ORDER BY n, id LIMIT 200", (self.g, n, i))
            for r in rows:
                yield r[2], r[3]
            if len(rows) < 200:
                return
            n, i = rows[-1][:2]


class Packed(Mapping):
    """읽기 전용 {열쇠: 값}. 값은 꺼낼 때마다 새로 푼다 — 꺼낸 것을 고쳐도 원본은 그대로."""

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

    def items(self):
        return ((k, json.loads(b)) for k, b in self._raw.items())

    def values(self):
        return (json.loads(b) for _, b in self._raw.items())


class PackedRW(Packed):
    """고쳐 쓸 수 있는 묶음(가이던스 장부·옛 결산단신 누계). 꺼낸 값을 고쳤으면 다시 넣어야 남는다."""

    def __setitem__(self, k, v):
        self._raw[k] = enc(v)

    def merge(self, k, upd):
        cur = self.get(k) or {}
        cur.update(upd)
        self[k] = cur

    def chunks(self):
        """통째 JSON 을 조금씩(바이트)."""
        sep = b"{"
        for k, b in self._raw.items():
            yield sep + json.dumps(k, ensure_ascii=False).encode() + b":" + b
            sep = b","
        yield b"{}" if sep == b"{" else b"}"


def chunks(d):
    """묶음이 섞인 dict -> JSON 바이트를 조금씩. 묶음은 풀지 않고 이어 붙인다."""
    if isinstance(d, PackedRW):
        yield from d.chunks()
        return
    sep = b"{"
    for k, v in d.items():
        yield sep + json.dumps(k, ensure_ascii=False).encode() + b":"
        if isinstance(v, PackedRW):
            yield from v.chunks()
        else:
            yield json.dumps(v, ensure_ascii=False).encode()
        sep = b","
    yield b"{}" if sep == b"{" else b"}"


def pre_id(ev):
    """적시공시(결산단신 전 속보·예상 수정)의 사건 번호에 꼬리표와 문서 번호 — 같은 분에 나온 그 회사 결산단신이나 다른 수정 공시와
    번호가 같아 뒤에 온 쪽이 '이미 다룬 것'으로 사라질 수 있었다(12/24)."""
    if ev.get("preInfo") and "/pre/" not in ev["id"]:
        ev["id"] += "/pre/" + PurePosixPath(ev.get("url") or "").stem
    return ev["id"]


# ── 아래는 자식 프로세스(pack.py)가 쓴다 ─────────────────────────────────
def _h(b):
    import hashlib
    return hashlib.md5(b).digest()[:8]


def meta(c, k, default=None):
    r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def set_meta(c, k, v):
    c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES(?, ?)", (k, json.dumps(v)))


def sync(c, g, new, scope=None):
    """묶음 g 를 new({열쇠: (차례, 바이트)})로. 바뀐 것만 적는다. scope(열쇠) 가 참인 것만 없어진 것으로 본다(없으면 전부).
    -> 바뀐 열쇠의 옛 바이트 {열쇠: 바이트 또는 None}"""
    old = {k: (h, n) for k, h, n in c.execute("SELECT k, h, n FROM kv WHERE g=?", (g,))}
    ch = {}
    for k, (n, b) in new.items():
        h, o = _h(b), old.get(k)
        if o is None:
            c.execute("INSERT INTO kv(g, k, n, h, v) VALUES(?, ?, ?, ?, ?)", (g, k, n, h, b))
            ch[k] = None
        elif o[0] != h:
            ch[k] = c.execute("SELECT v FROM kv WHERE g=? AND k=?", (g, k)).fetchone()[0]
            c.execute("UPDATE kv SET n=?, h=?, v=? WHERE g=? AND k=?", (n, h, b, g, k))
        elif o[1] != n:
            c.execute("UPDATE kv SET n=? WHERE g=? AND k=?", (n, g, k))
    c.executemany("DELETE FROM kv WHERE g=? AND k=?", [(g, k) for k in old if k not in new and (scope is None or scope(k))])
    return ch


def done(c):
    """다 적은 뒤 — WAL 을 본 파일로 옮겨 줄인다(읽는 쪽이 붙들고 있으면 다음에)."""
    try:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error:
        pass
    c.close()
