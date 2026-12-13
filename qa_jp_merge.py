# -*- coding: utf-8 -*-
"""qa_jp.yml 의 일꾼(조각)들이 낸 결과를 하나로 합친다(12/12 — 열둘이 나눠 돈다).

각 조각은 자기 몫 회사(scrape_qa_jp.in_shard)만 고친 qa_jp.json · qa_ai_jp.json · qa/jp_*.json 을 낸다.
남의 몫 칸은 옛 값이므로 **제 몫 회사의 칸만** 가져온다 — 그래야 늦게 합친 조각이 앞 조각의 새 값을 덮지 않는다.

    python qa_jp_merge.py shards/      # shards/shard-0/data/... 를 data/ 로 합친다. more 를 GITHUB_OUTPUT 에.
"""
import json
import os
import shutil
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent


def mine(code, i, n):
    return zlib.crc32(code.encode()) % n == i


def main():
    root = Path(sys.argv[1])
    n = int(os.environ.get("QA_SHARDS", "12"))
    rec = json.loads((HERE / "data/qa_jp.json").read_text(encoding="utf-8"))
    try:
        led = json.loads((HERE / "data/qa_ai_jp.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        led = {}
    try:
        seed = json.loads((HERE / "data/qa_jp_seed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seed = {}
    more, files, got = False, 0, 0
    for d in sorted(root.glob("shard-*")):
        i = int(d.name.split("-")[1])
        try:
            sr = json.loads((d / "data/qa_jp.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"  {d.name}: qa_jp.json 없음")
            continue
        got += 1
        for k, v in sr.items():
            if not isinstance(v, dict):
                continue
            dst = rec.setdefault(k, {})
            for c in [c for c in dst if mine(c, i, n)]:
                if c not in v:
                    dst.pop(c)                 # 조각이 지운 칸(찾음 → miss 에서 빠짐)
            for c, x in v.items():
                if mine(c, i, n):
                    dst[c] = x
        try:
            sl = json.loads((d / "data/qa_ai_jp.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            sl = {}
        if sl.get("v") != led.get("v"):
            led = {k: v for k, v in sl.items() if not isinstance(v, dict)} | {k: {} for k, v in sl.items() if isinstance(v, dict)}
        for k, v in sl.items():
            if isinstance(v, dict):
                dst = led.setdefault(k, {})
                for kk, x in v.items():
                    if mine(kk.split("|")[0], i, n):
                        dst[kk] = x
            elif k in ("ts", "limited"):
                led[k] = max(str(led.get(k) or ""), str(v or ""))
        try:                                                # 에이전트가 찾은 IR 주소(ai_qa_seed_jp.py)
            ss = json.loads((d / "data/qa_jp_seed.json").read_text(encoding="utf-8"))
            for k in ("seed", "tried", "agent"):
                for c, x in (ss.get(k) or {}).items():
                    if mine(c, i, n):
                        seed.setdefault(k, {})[c] = x
        except (OSError, ValueError):
            pass
        for f in (d / "data/qa").glob("jp_*.json"):
            if mine(f.stem[3:], i, n):
                shutil.copyfile(f, HERE / "data/qa" / f.name)
                files += 1
        if (d / "more").exists() and (d / "more").read_text().strip() == "1":
            more = True
    (HERE / "data/qa_jp.json").write_text(json.dumps(rec, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    if seed:
        (HERE / "data/qa_jp_seed.json").write_text(json.dumps(seed, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    (HERE / "data/qa_ai_jp.json").write_text(json.dumps(led, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"조각 {got}개 합침 · 회사 파일 {files}개 · 질의응답 자료 있는 회사 {len(rec.get('docs') or {})} · 이어달리기 {int(more)}")
    try:
        Path(os.environ.get("GITHUB_OUTPUT", "/dev/null")).open("a").write(f"more={1 if more else 0}\n")
    except OSError:
        pass


if __name__ == "__main__":
    main()
