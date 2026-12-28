"""가벼운 페이지 만들기 — 통짜 payload(약 26MB)를 '늘 받는 것'과 '회사를 누를 때 받는 조각'으로 나눈다(12/24).

페이지를 열 때마다 압축해서 8MB 를 받았는데 한 번 열어 실제로 보는 회사는 몇 곳뿐이다. 그래서
  index.html       캘린더·검색·현황판에 쓰는 것 + "lz"(조각 목록·회사마다 마지막 분기)
  data/co/00~ff.json   {종목: {fin, seg, geo, …}} — 종목 열쇠를 셈해 256칸에 나눠 담는다
화면(build.py 의 coNeed)은 회사를 누를 때 그 조각 하나(압축 약 33KB)만 받는다.
서버·수집기·es_chart 는 realtime/pack.py 의 load_payload 로 예전 통짜와 똑같이 되돌려 읽는다.
만들 때마다 되돌려서 원본과 같은지 견주고(check), 다르면 예전처럼 통짜로 싣는다 — 숫자가 달라지는 일은 없다.
"""
import hashlib
import json
from pathlib import Path

from realtime import pack

# 실시간 서버(railway 가지)가 조각을 읽을 줄 아는 판으로 바뀐 뒤에 True 로 — 옛 서버는 조각을 몰라 이력이 비게 된다(12/24)
ON = False
N = 256
# 화면이 **그 회사 하나**를 볼 때만 쓰는 것. 여기 없는 큰 묶음은 페이지에 그대로 실린다(여러 회사를 한꺼번에 훑는 것은 넣지 말 것 —
# gpKr 은 실적 비교가 통째로 쓰고, board 는 현황판이다).
PER_CO = ("fin", "seg", "sop", "geo", "ann", "sur", "holders", "desc", "descKo", "ord", "briefs", "fcst",
          "qa", "conf", "acq", "segNone", "geo2", "geoy", "kpi")
DROP = ("px",)                                   # 화면도 서버도 안 쓴다(스크리너가 있을 때 쓰던 것)
TAIL = ("board", "gpKr", "monthlyNum")           # 첫 화면(캘린더)보다 나중에 와도 되는 것
CO_COLS = (9, 1, 2, 5, 6, 7, 8)                  # 캘린더 줄에서 회사마다 되풀이되는 칸(시장·코드·이름·업종·거래소·원문·변환등급)


def dumps(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def pack_rows(rows):
    """캘린더 줄 1만 8천 개 — 회사 이름·업종을 줄마다 되풀이하지 않게 회사 표를 따로 둔다(압축 605KB → 240KB)."""
    w = {len(r) for r in rows}
    if len(w) != 1:
        return None
    w = w.pop()
    idx, ref = {}, []
    for r in rows:
        t = tuple(r[j] for j in CO_COLS)
        ref.append(idx.setdefault(t, len(idx)))
    cols = []
    for j in range(w):
        if j in CO_COLS:
            cols.append(None)
            continue
        c = [r[j] for r in rows]
        u = {}
        coded = {"i": [u.setdefault((type(x).__name__, x), len(u)) for x in c]}
        coded = {"u": [k[1] for k in u], **coded}
        cols.append(min((c, coded), key=lambda x: len(dumps(x))))
    return {"k": list(CO_COLS), "co": [list(c) for c in zip(*idx)], "ref": ref, "r": cols}


def split(p):
    """통짜 payload(split_payload 를 거친 것) -> (가벼운 payload, {조각 번호: 글})"""
    per = [k for k in PER_CO if isinstance(p.get(k), dict)]
    shards = [{} for _ in range(N)]
    for x in per:
        for k, v in p[x].items():
            shards[pack.lz_no(k, N)].setdefault(k, {})[x] = v
    texts = [dumps(dict(sorted(s.items()))) for s in shards]
    # 회사마다 마지막 분기 끝날 · 마지막 분기 이름 · 미국 EPS 발표 표시 — 캘린더의 「발표됨」과 실시간 공시 판단에 쓴다
    days, labs, co = {}, {}, {}
    done = {}
    for k, f in p.get("fin", {}).items():
        lab = next((q[0] for q in reversed(f.get("points") or []) if q[1] is not None), None)
        co[k] = [days.setdefault(f.get("last"), len(days)), labs.setdefault(lab, len(labs))]
        if (f.get("eps") or {}).get("done"):
            done[k] = f["eps"]["done"]
    rz = pack_rows(p["rows"])
    lz = {"v": [hashlib.md5(t.encode("utf-8")).hexdigest()[:8] for t in texts], "ks": [k for k in p if k not in DROP],
          "per": per, "days": list(days), "labs": list(labs), "done": done}
    if rz:                                                       # 회사 표 차례에 맞춰 열쇠를 안 적는다
        keys, seen = [f"{m}:{c}" for m, c in zip(rz["co"][0], rz["co"][1])], set()
        lz["at"] = []
        for k in keys:
            lz["at"].append(co[k] if k in co and k not in seen else 0)
            seen.add(k)
        lz["more"] = {k: v for k, v in co.items() if k not in seen}
    else:
        lz["at"], lz["more"] = [], co
    front, tail = {}, {}
    for k, v in p.items():
        if k in per or k in DROP or k == "split":
            continue
        if k == "rows" and rz:
            front["rowz"] = rz
        elif k in TAIL:
            tail[k] = v
        else:
            front[k] = v
    return {**front, "lz": lz, "split": 1, **tail}, texts


def check(p, lite, texts):
    """되돌렸을 때 원본과 똑같은가(차례까지)."""
    back = pack.unlite(json.loads(dumps(lite)), lambda path: texts[int(path.split("/")[-1][:2], 16)])
    want = {k: v for k, v in json.loads(dumps(p)).items() if k not in DROP}
    return list(back) == list(want) and back == want


def write(root, texts):
    """달라진 조각만 쓴다."""
    n = 0
    for i, t in enumerate(texts):
        f = Path(root) / pack.lz_name(i)
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists() or f.read_text(encoding="utf-8") != t:
            f.write_text(t, encoding="utf-8")
            n += 1
    return n
