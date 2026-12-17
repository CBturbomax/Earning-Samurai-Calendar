"""일본 주요 주주 — 주간 갱신(키 없이). 주 1회 예약 세션이 돌린다. 순서는 tools/ai/HOLDERS_JP_WEEK.md.

  python tools/ai/holders_jp_week.py since              # 지난번에 어디까지 봤나(다음 조회 시작일)
  python tools/ai/holders_jp_week.py pick 목록.json…    # 한 주치 5% 보고 목록(jp_disclosures 결과 그대로) → 우리 표가 있는 회사만
  python tools/ai/holders_jp_week.py merge 조각.json 끝날짜   # 고친 표를 검사해 data/holders.json 에, 끝날짜를 기록

조각 꼴: {"jp:6098": {"asof": "YYYY-MM-DD", "rows": [...], "mg"?: {...}}, ...}
검사에 걸린 회사는 싣지 않고 이유를 찍는다(지어 넣은 값·깨진 값을 막는다). 의도 docs/intent/shareholders.md
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
H = ROOT / "data" / "holders.json"
ST = ROOT / "data" / "holders_jp_week.json"
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
CODE = re.compile(r"^([0-9][0-9A-Z]{3})\s")


def load(p, d):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return d


def bad(v, old):
    rows = v.get("rows") or []
    if not rows:
        return "줄 없음"
    if len(rows) > 8:
        return "줄 8개 넘음"
    if v.get("asof") and not DATE.match(v["asof"]):
        return "asof 꼴"
    t = 0
    for r in rows:
        p = r.get("p")
        if not r.get("n") or not isinstance(p, (int, float)) or not 0 < p <= 100:
            return "지분율 이상: %s" % r.get("n")
        t += p
        mm = r.get("mm")
        if mm:
            s = sum(x.get("p") or 0 for x in mm)
            if s and abs(s - p) > 0.6:
                return "일가 합계 안 맞음: %s" % r["n"]
    if t > 100.5:
        return "합계 100 넘음"
    keep = {r["n"] for r in old.get("rows", []) if r.get("f")}
    now = {r["n"] for r in rows}
    if keep - now:
        return "창업주 줄이 사라짐: %s" % ", ".join(keep - now)
    g = v.get("mg")
    if g is not None and not (g.get("lt1") or isinstance(g.get("p"), (int, float)) and 0 <= g["p"] <= 100):
        return "경영진 합계 이상"
    return ""


def main():
    a = sys.argv[1:]
    st = load(ST, {"last": "2026-12-07", "runs": []})
    if not a or a[0] == "since":
        nxt = date.fromisoformat(st["last"]) + timedelta(days=1)
        print("다음 조회:", nxt.isoformat(), "~ 오늘 (jp_disclosures doc_type=350, date=오늘, days=그 사이 일수·최대 14)")
        return
    co = load(H, {})["co"] if H.exists() else {}
    if a[0] == "pick":
        hit = {}
        for f in a[1:]:
            d = load(Path(f), {})
            for g in d.get("groups", []):
                for t in g.get("targets", []):
                    m = CODE.match(t)
                    if m and "jp:" + m.group(1) in co:
                        hit.setdefault("jp:" + m.group(1), []).append(g["filer"])
            for r in d.get("docs", d.get("items", [])):
                c = str(r.get("target_code") or r.get("target") or "")[:4]
                if "jp:" + c in co:
                    hit.setdefault("jp:" + c, []).append(r.get("filer", ""))
        for k, fs in sorted(hit.items()):
            print(k, "|", " · ".join(sorted(set(fs))))
        print("우리 표가 있는 회사 %d곳" % len(hit))
        return
    if a[0] == "merge":
        frag, end = load(Path(a[1]), {}), a[2]
        if not DATE.match(end):
            sys.exit("끝날짜 꼴: YYYY-MM-DD")
        h = load(H, {})
        n = 0
        for k, v in frag.items():
            if k not in h["co"]:
                print("건너뜀(표 없음)", k)
                continue
            why = bad(v, h["co"][k])
            if why:
                print("거름", k, why)
                continue
            e = h["co"][k]
            v["rows"].sort(key=lambda r: -r["p"])
            e["rows"] = v["rows"]
            if v.get("asof"):
                e["asof"] = v["asof"]
            if v.get("mg"):
                e["mg"] = v["mg"]
            n += 1
        H.write_text(json.dumps(h, ensure_ascii=False, separators=(",", ":")))   # 저장소의 꼴 그대로(한 줄)
        st["last"] = end
        st["runs"] = (st.get("runs", []) + [{"end": end, "updated": n, "keys": sorted(frag)}])[-30:]
        ST.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n")
        print("고침 %d곳, 기록 끝날짜 %s" % (n, end))


main()
