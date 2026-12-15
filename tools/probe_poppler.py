# 임시 진단: 실시간 서버가 새로 떴는지
import urllib.request
U = open("realtime/URL").read().strip()
def get(p, n=20):
    try:
        return urllib.request.urlopen(U + p, timeout=n).read().decode("utf-8", "replace")
    except Exception as e:
        return f"ERR {e!r}"
print("health:", get("/health")[:900])
lines = get("/api/log", 40).splitlines()
print("log lines:", len(lines))
for l in lines[:6] + lines[-25:]:
    print(l[:220])
