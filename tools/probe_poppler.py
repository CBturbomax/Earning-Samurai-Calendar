"""임시(12/15): 최근 40일 월차 공시의 글자 칸(poppler·우리 해석기)을 로그로 내보낸다 — 표 규칙 A/B 를 밖에서 돌리려고."""
import json, sys, time, gzip, base64
from datetime import date, timedelta
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import pdftext  # noqa
import scrape_mon_jp as M  # noqa
rows = json.loads((HERE/"data"/"monthly_jp.json").read_text(encoding="utf-8"))["rows"]
cut = (date.today() - timedelta(days=40)).isoformat()
todo = [r for r in rows if r.get("doc") and r["date"] >= cut]
t0 = time.time()
for r in todo:
    if time.time() - t0 > 1500: print("시간 끝"); break
    data = M.get(r["doc"])
    if not data: continue
    try:
        pop = pdftext.poppler_cells(data, 12)
    except Exception: pop = None
    try:
        our = pdftext.extract_cells(data, 12)
    except Exception: our = None
    blob = {"doc": r["doc"], "date": r["date"], "code": r["code"], "title": r.get("title",""), "period": r.get("period"), "pop": pop, "our": our}
    print("DUMP " + base64.b64encode(gzip.compress(json.dumps(blob, ensure_ascii=False).encode())).decode())
