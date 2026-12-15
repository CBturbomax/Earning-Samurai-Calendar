"""임시 진단(12/15): 12월 공시에서 마지막 달이 빠지는 원인 — 표를 줄째로 찍는다. 로그에만."""
import json, sys, subprocess, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import montable, pdftext  # noqa
import scrape_mon_jp as M  # noqa
docs = [
 ("212A","2026-12-01","https://www.release.tdnet.info/inbs/140120261201590046.pdf"),
 ("7564","2026-12-01","https://www.release.tdnet.info/inbs/140120261201589627.pdf"),
 ("7649","2026-12-15","https://www.release.tdnet.info/inbs/140120261215596924.pdf"),
 ("2698","2026-12-08","https://www.release.tdnet.info/inbs/140120261208592954.pdf"),
 ("8166","2026-12-03","https://www.release.tdnet.info/inbs/140120261203591101.pdf"),
 ("7678","2026-12-07","https://www.release.tdnet.info/inbs/140120261207592554.pdf"),
 ("9251","2026-12-03","https://www.release.tdnet.info/inbs/140120261203591216.pdf"),
]
rows = json.loads((HERE/"data"/"monthly_jp.json").read_text(encoding="utf-8"))["rows"]
title = {r["doc"]: r.get("title","") for r in rows}
for code, day, url in docs:
    print("\n" + "="*30, code, day, url)
    data = M.get(url)
    if not data:
        print("받기 실패"); continue
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data); f.flush()
        print(subprocess.run(["pdftotext","-layout","-l","3",f.name,"-"],capture_output=True).stdout.decode("utf-8","replace")[:5000])
    for ln in pdftext.poppler_cells(data, 3)[:80]:
        print("CELLS", ln)
    for pp in (True, False):
        g = montable.read(data, day, title=title.get(url,""), prefer_poppler=pp)
        print("READ pp=%s" % pp, json.dumps({k: v for k, v in (g or {}).items() if k != "series"}, ensure_ascii=False)[:1500])
        print("SERIES", json.dumps((g or {}).get("series"), ensure_ascii=False)[:1500])
    gr = montable._read(data, day, 12, title.get(url,""), pdftext.poppler_cells)
    print("RAW_POP", json.dumps(gr, ensure_ascii=False)[:2000])
