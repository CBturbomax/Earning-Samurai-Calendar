"""임시 A/B(12/15): 고친 montable 과 main 의 montable 을 최근 40일 월차 공시 전부에 돌려 달라진 것을 전부 찍는다. 로그에만."""
import json, sys, subprocess, types, time
from datetime import date, timedelta
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import montable as NEW  # noqa
import scrape_mon_jp as M  # noqa
subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", "main"], cwd=HERE)
src = subprocess.run(["git", "show", "FETCH_HEAD:montable.py"], capture_output=True, text=True, cwd=HERE).stdout
OLD = types.ModuleType("montable_old"); OLD.__file__ = str(HERE / "montable_old.py")
assert "def read" in src
exec(compile(src, "montable_old.py", "exec"), OLD.__dict__)
rows = json.loads((HERE/"data"/"monthly_jp.json").read_text(encoding="utf-8"))["rows"]
cut = (date.today() - timedelta(days=40)).isoformat()
todo = [r for r in rows if r.get("doc") and r["date"] >= cut]
print("대상", len(todo))
tot = {"gain_latest": 0, "gain": 0, "lost": 0, "changed": 0, "same": 0, "fail": 0}
t0 = time.time()
for r in todo:
    if time.time() - t0 > 1500: print("시간 끝"); break
    data = M.get(r["doc"])
    if not data: tot["fail"] += 1; continue
    try:
        a = OLD.read(data, r["date"], title=r.get("title",""), prefer_poppler=True) or {}
        b = NEW.read(data, r["date"], title=r.get("title",""), prefer_poppler=True) or {}
    except Exception as e:
        print("터짐", r["code"], e); continue
    A = {x["period"]: (x.get("yoy"), x.get("rev")) for x in a.get("rows") or []}
    B = {x["period"]: (x.get("yoy"), x.get("rev")) for x in b.get("rows") or []}
    if A == B: tot["same"] += 1; continue
    gain = sorted(set(B)-set(A)); lost = sorted(set(A)-set(B)); ch = sorted(p for p in set(A)&set(B) if A[p]!=B[p])
    tot["gain"] += bool(gain); tot["lost"] += bool(lost); tot["changed"] += bool(ch)
    tot["gain_latest"] += r["period"] in gain
    print(f"DIFF {r['code']} {r['date']} {r['period']} {r.get('name','')} | {r.get('title','')[:40]}")
    print("   +", [(p, B[p]) for p in gain]); 
    if lost: print("   -", [(p, A[p]) for p in lost])
    if ch: print("   ~", [(p, A[p], B[p]) for p in ch])
print("합계", tot)
