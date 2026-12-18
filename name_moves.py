# -*- coding: utf-8 -*-
"""회사 이름이 바뀐 것을 잡아 두는 장부(회원님 12/18 「베이진이 비원 메디슨으로 바뀌어 못 찾았다. 이름이 바뀌면 알아서 새 이름으로,
한동안은 (구 옛 이름)도 같이」).

data/name_moves.json
  seen  = {열쇠: {"src": 원문 이름, "ko": 화면 이름, "d": 마지막으로 본 날, "fp": [[분기, 매출]…]}}
  moves = {열쇠: {"old": 옛 화면 이름, "old_src": 옛 원문, "src": 새 원문, "since": 잡은 날, "from": 옛 열쇠(종목 코드가 바뀐 때)}}

잡는 길 둘:
1) 같은 열쇠의 원문 이름이 **딴 이름**으로 바뀌었다(BEIGENE → BEONE MEDICINES). 약칭↔정식 이름, 법인 꼬리(Inc.·-W·HD),
   띄어쓰기 차이는 같은 이름으로 본다(same). 일본은 원천이 약칭(ＭＶ東海)과 정식 이름(マックスバリュ東海)을 오가서 글자로는
   못 가린다 — 그래서 TDnet 에 「商号変更」 공시를 낸 회사만 바뀐 것으로 본다(data/jp_shogo.json, scrape_jp_tdnet.py).
2) **종목 코드까지** 바뀌었다(PSTG 퓨어스토리지 → P 에버퓨어). 사라진 열쇠와 새로 생긴 열쇠의 지난 분기 매출이 셋 이상
   똑같으면 같은 회사다.

build.py 가 읽는다 — 잡은 날부터 180일은 「새 이름(구 옛 이름)」, 사람 사전(NOTABLE·NAMES) 이름이 옛 이름 그대로면 그 사전은 안 쓴다.
ai_names.py 도 읽는다 — 옛 사전 이름만 있는 회사는 새 이름을 다시 묻는다.
주인은 ai_names.yml 의 ledger 일 하나다. 표준 라이브러리만.
"""
import json
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "name_moves.json"
SHOGO = HERE / "data" / "jp_shogo.json"
SHOW_DAYS = 180              # (구 옛 이름)을 붙여 두는 기간
KEEP_DAYS = 400
OLD_TAG = re.compile(r"\(구 [^()]*\)$")

_LEGAL = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|llc|lp|nv|sa|ag|se|ab|asa|oyj|spa|bv|"
    r"holdings?|hldgs?|group|grp|the|class [a-c]|cl [a-c]|common stock|ordinary shares?|american depositary shares?|"
    r"ads|adr|sponsored|new|international|intl|technologies|technology|tech|kk)\b")
_JPW = re.compile(r"株式会社|ホールディングス|グループ|hd|㈱|\(株\)")


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = OLD_TAG.sub("", s)
    s = _JPW.sub(" ", s)
    s = re.sub(r"-(w|sw|s|b|r|drs|h|p|u)\b", " ", s)       # 홍콩 주식 꼬리
    s = s.replace(".", "")
    s = _LEGAL.sub(" ", s)
    return re.sub(r"[^0-9a-z\u3040-\u30ff\u3400-\u9fff가-힣]+", "", s)


def same(a, b):
    """같은 회사 이름의 다른 표기인가. 모르면 같다고 본다 — 잘못 '바뀌었다'고 붙이는 쪽이 더 나쁘다."""
    x, y = norm(a), norm(b)
    if not x or not y or x == y or x in y or y in x:
        return True
    if x[:3] == y[:3]:
        return True                                      # 약칭(거래소 이름)과 정식 이름
    gx = {x[i:i + 2] for i in range(len(x) - 1)} or {x}
    gy = {y[i:i + 2] for i in range(len(y) - 1)} or {y}
    return len(gx & gy) / len(gx | gy) >= 0.34


def base(ko):
    return OLD_TAG.sub("", ko or "").strip()


def load(path=OUT):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("seen", {})
    d.setdefault("moves", {})
    return d


def active(d=None, today=None):
    """화면에 (구 …)를 붙일 것 — 잡은 날부터 SHOW_DAYS 안."""
    d = d if d is not None else load()
    t = today or date.today()
    out = {}
    for k, m in d.get("moves", {}).items():
        try:
            if (t - date.fromisoformat(m["since"])).days <= SHOW_DAYS:
                out[k] = m
        except (KeyError, ValueError):
            pass
    return out


def _payload():
    h = (HERE / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<script[^>]*id="payload"[^>]*>(.*?)</script>', h, re.S)
    return json.loads(m.group(1))


def _fp(pk):
    pts = [p for p in (pk or {}).get("points") or [] if len(p) > 1 and p[1]]
    return [[p[0], p[1]] for p in pts[-4:]]


def update(today=None):
    t = today or date.today()
    ts = t.isoformat()
    D = _payload()
    fin = D.get("fin") or {}
    try:
        shogo = json.loads(SHOGO.read_text(encoding="utf-8")).get("rows", {})
    except (OSError, ValueError):
        shogo = {}
    led = load()
    seen, moves = led["seen"], led["moves"]
    # 열쇠마다 가장 옛 줄과 가장 새 줄 — 한 화면 안에 옛 이름 줄(8월 발표)과 새 이름 줄(11월 발표)이 같이 있다(12/18 7606 ユナイテッドアローズ → ＴＡＢＡＹＡ)
    cur, first = {}, {}
    for r in (D.get("rows") or []) + (D.get("nodate") or []):
        try:
            k = r[9] + ":" + r[1]
        except (IndexError, TypeError):
            continue
        v = (r[0] or "9999", r[7] or r[2] or "", base(r[2]))
        if k not in cur or v[0] >= cur[k][0]:
            cur[k] = v
        if k not in first or v[0] < first[k][0]:
            first[k] = v
    cur = {k: (v[1], v[2]) for k, v in cur.items()}

    def moved(k, old_src, src):
        if not old_src or not src or old_src == src or same(old_src, src):
            return False
        mkt, code = k.split(":", 1)
        hit = shogo.get(code)
        return mkt != "jp" or bool(hit and (t - date.fromisoformat(hit[0])).days <= 540)

    new_moves = []
    for k, (src, ko) in cur.items():
        p = seen.get(k) or {}
        f = first[k]
        if moved(k, p.get("src"), src):
            old, old_src = p.get("ko") or p["src"], p["src"]
        elif k not in moves and moved(k, f[1], src):
            old, old_src = f[2] or f[1], f[1]
        else:
            continue
        moves[k] = {"old": old, "old_src": old_src, "src": src, "since": ts}
        new_moves.append(k)
    # 종목 코드까지 바뀐 것 — 새로 생긴 열쇠 ↔ 최근에 사라진 열쇠, 같은 시장, 지난 분기 매출 셋 이상 같음
    gone = {k: v for k, v in seen.items() if k not in cur and v.get("fp")
            and (t - date.fromisoformat(v["d"])).days <= 90}
    for k in cur:
        if k in seen or k in moves or not gone:
            continue
        fp = {tuple(x) for x in _fp(fin.get(k))}
        if len(fp) < 3:
            continue
        for g, v in gone.items():
            if g.split(":")[0] == k.split(":")[0] and len(fp & {tuple(x) for x in v["fp"]}) >= 3:
                moves[k] = {"old": v.get("ko") or v.get("src"), "old_src": v.get("src"), "src": cur[k][0],
                            "since": ts, "from": g}
                new_moves.append(k)
                break
    for k, (src, ko) in cur.items():
        e = seen.setdefault(k, {})
        e.update(src=src, ko=ko, d=ts)
        fp = _fp(fin.get(k))
        if fp:
            e["fp"] = fp
    cut = (t - timedelta(days=KEEP_DAYS)).isoformat()
    led["seen"] = {k: v for k, v in seen.items() if v.get("d", "") >= cut}
    led["moves"] = {k: v for k, v in moves.items() if v.get("since", "") >= cut}
    OUT.write_text(json.dumps(led, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    for k in new_moves:
        m = led["moves"][k]
        print(f"이름 바뀜: {k} {m['old']} → {m['src']}" + (f" (옛 코드 {m['from']})" if m.get("from") else ""))
    print(f"이름 장부: 본 회사 {len(led['seen']):,} · 바뀐 이름 {len(led['moves'])}곳(새로 {len(new_moves)})")


if __name__ == "__main__":
    update()
