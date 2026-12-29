"""px.py 를 그대로 돌리되, 서버가 준 답도 /tmp/seed/raw 에 남긴다. python3 seed.py <keychart 폴더>"""
import json, os, sys
from pathlib import Path
os.environ["PX_SECS"] = "1300"
K = Path(sys.argv[1]); sys.path.insert(0, str(K)); os.chdir(K)
import px
R = Path("/tmp/seed/raw"); R.mkdir(parents=True, exist_ok=True); ask = px.ask
def a(k):
    d = ask(k); (R / (k.replace(":", "-") + ".json")).write_text(json.dumps(d)); return d
px.ask = a; px.main()
import shutil; shutil.copytree("px", "/tmp/seed/px")
for f in sorted(Path("px").glob("*.json")):
    d = json.loads(f.read_text())
    if "no" in d or len(d.get("ev", [])) < 4: print("★눈여겨볼 곳", f.stem, "주가 없음" if "no" in d else f"발표일 {len(d['ev'])}")
