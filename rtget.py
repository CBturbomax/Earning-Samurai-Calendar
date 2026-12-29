"""실시간 서버(Railway)에서 JSON 받기 — gzip 으로 달라고 한다.

빌드·수집기가 몇 분마다 /api/jpfinraw·/api/guide(각 10MB)·/api/jpsegraw(12MB)를 압축 없이 받아 가
Railway 의 밖으로 나가는 양이 한 달 1,096GB · 55달러였다(11/28). gzip 이면 6분의 1 안팎.
서버가 압축을 안 해 줘도(옛 판) 그대로 읽는다."""
import gzip
import hashlib
import json
import os
import random
import urllib.error
import urllib.request


def due(p=0.125):
    """옛 이력처럼 하루 몇 번 안 바뀌는 큰 덩어리(/api/jpfinraw·guide 각 10MB, jpsegraw 12MB)는 빌드 여덟 번에 한 번꼴로만
    받는다 — 나머지는 저장소에 남은 지난 사본(financials_jp_old.json · guide_site.json · segments_jp.json raw)을 쓴다.
    빌드가 몇 분마다 돌아 이것만으로 하루 수백 번이었다(11/28). RT_FULL=1 이면 늘 받는다."""
    return os.environ.get("RT_FULL") == "1" or random.random() < p


def file_md5(path):
    """파일의 md5(서버 ETag 와 같은 꼴). 없으면 ''."""
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return ""


def get_json(url, timeout=30, have=None):
    """have = 지난번 받은 그대로 저장해 둔 파일. 서버 것과 같으면(ETag) 몸통 없이 304 → None 을 돌려준다(그 파일을 그대로 쓰면 된다)."""
    return get_tagged(url, file_md5(have) if have else "", timeout)[0]


def get_tagged(url, tag="", timeout=30):
    """-> (JSON, 받은 바이트의 md5). tag(지난번 md5)가 서버 것과 같으면 (None, tag) — 받은 그대로가 아니라
    **고쳐서** 저장하는 자료(guide_site.json)는 파일 md5 대신 이 md5 를 따로 적어 두었다가 넘긴다."""
    h = {"User-Agent": "es-build", "Accept-Encoding": "gzip"}
    if tag:
        h["If-None-Match"] = f'"{tag}"'
    req = urllib.request.Request(url, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, tag
        raise
    with r:
        b = r.read()
        if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
            b = gzip.decompress(b)
    return json.loads(b), hashlib.md5(b).hexdigest()
