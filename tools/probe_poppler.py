# 임시 진단: 실시간 서버의 월차 처리 로그 보기
import json, urllib.request
U = open("realtime/URL").read().strip()
def get(p, n=20):
    try:
        return urllib.request.urlopen(U + p, timeout=n).read().decode("utf-8", "replace")
    except Exception as e:
        return f"ERR {e!r}"
print("health:", get("/health")[:200])
log = get("/api/log", 40)
lines = log.splitlines()
print("log lines:", len(lines), "first:", lines[0][:120] if lines else "")
for l in lines:
    if "월차" in l or "텔레그램" in l or "Railway" in l or "한도" in l:
        print(l[:260])
st = get("/api/stats")
print("stats:", st[:1500])
mon = get("/api/mon", 30)
try:
    d = json.loads(mon); print("mon codes:", len(d.get("codes", {})))
    for c in ("212A", "7564", "2698", "7649"):
        m = (d["codes"].get(c) or {}).get("months") or {}
        print(c, sorted(m)[-2:])
except Exception as e:
    print("mon ERR", e, mon[:200])
