# -*- coding: utf-8 -*-
"""크롤러(scrape_qa_jp.py)가 질의응답 자료를 못 찾은 일본 회사 — Codex 에이전트가 웹을 뒤져 IR 주소를 찾는다(12/12 회원님
"홈페이지든 어디든 자료 있잖아, 아스트라 6.3 에이전트 스웜으로 개빠르게").

에이전트(codex exec, 웹 검색만 — 셸은 읽기 전용이라 저장소·토큰을 못 건드린다)가 답한 주소는 **여기서 직접 받아 확인한 것만** 싣는다 — PDF 머리(%PDF) 또는
본문에 질의응답 표지(質疑·Q&A·質問)가 있어야 한다. 에이전트가 지어낸 주소는 받기에서 떨어진다(틀린 값 < 빈 값).

쓰는 파일: data/qa_jp_seed.json — {"seed": {코드: {"pages": [...], "qa": [{url,label,date}]}}, "tried": {코드: 날짜}}.
scrape_qa_jp.py 가 seed 의 pages 를 크롤 시작점으로, qa 를 자료로 쓴다.

    python ai_qa_seed_jp.py            # 이 조각(QA_SHARD) 몫 중 자료 없는 회사
    python ai_qa_seed_jp.py 7974 6758  # 이 회사들만(찍어 본다)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import ai_seg
import scrape_qa_jp as S

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "qa_jp_seed.json"
SECS = int(os.environ.get("QA_SEED_SECS", "780"))
WORKERS = int(os.environ.get("QA_SEED_WORKERS", "8"))
RETRY_DAYS = 7
PV = "3"                     # 3: 클로드(웹 검색·웹 읽기)로 다시 묻는다(12/13)                     # 묻는 글을 바꾸면 올린다 — 옛 글로 못 찾은 회사를 다시 묻는다

PROMPT = """너는 웹 조사 도우미다. 일본 상장사 「{name}」(증권코드 {code}, 홈페이지 {home})의 **결산설명회 질의응답 자료**를 찾아라.

찾을 것
- 회사 공식 IR 사이트에 올라온 「質疑応答」「主な質疑応答」「質疑応答要旨」「Q&A」「主なご質問」「一問一答」 자료(PDF 또는 HTML). 결산설명회·컨퍼런스콜 것.
- 최근 4분기(2025년 10월 ~ 오늘) 것을 되도록 다.
- 질의응답 자료가 목록으로 나오는 IR 페이지(IRライブラリ·説明会資料·イベント) 주소도.
- 회사 IR 이 질의응답을 따로 안 올리고 다른 공식 경로(회사가 링크한 書き起こし 페이지 등)에 두었으면 그것도 된다. 증권사·뉴스·블로그 요약은 안 된다.

방법
- 웹 검색(예: "{name} 決算説明会 質疑応答", "site:도메인 質疑応答")으로 찾는다.
- 검색 결과에서 확인한 주소만 적는다. 짐작한 주소 금지(받아 보고 없으면 버려진다).

질의응답이 정말 없으면 그 대신
- 같은 기간의 결산설명회 자료(決算説明資料・決算説明会資料・プレゼンテーション資料, 발표 원고·スクリプト 가 있으면 그것) PDF 주소를 분기마다 하나씩 "pres" 에 적는다.
- 결산설명회 전문을 옮긴 書き起こし(예: finance.logmi.jp 기사)가 있으면 그것은 "qa" 에 적는다.

답은 JSON 하나만(다른 글 없이):
{{"pages": ["IR 페이지 주소"], "qa": [{{"url": "자료 주소", "label": "자료 제목 원문", "date": "YYYY-MM-DD 또는 빈 글자"}}], "pres": [{{"url": "...", "label": "...", "date": "..."}}]}}
못 찾았으면 {{"pages": [], "qa": [], "pres": []}}.
"""


def agent(prompt):
    if ai_seg.ENGINE != "codex":
        return agent_claude(prompt)
    return agent_codex(prompt)


def agent_claude(prompt):
    """claude -p — 웹 검색·웹 읽기만 허락(셸·파일 쓰기 없음). 회사 IR 페이지를 직접 열어 확인하며 찾는다."""
    cmd = ["claude", "-p", prompt, "--output-format", "text", "--max-turns", "30",
           "--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch",
           "--system-prompt", "You are a research assistant. Use web search and web fetch to find official Japanese IR documents. Reply with JSON only.",
           "--strict-mcp-config", "--disable-slash-commands"]
    if os.environ.get("AI_MODEL"):
        cmd += ["--model", os.environ["AI_MODEL"]]
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return "", "시간 초과"
    return r.stdout or "", ((r.stdout or "") + (r.stderr or ""))[-300:]


def agent_codex(prompt):
    with tempfile.NamedTemporaryFile("r", suffix=".txt", delete=False) as f:
        last = f.name
    cmd = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--color", "never",
           "--output-last-message", last, "-c", "tools.web_search=true",
           "-c", 'model_reasoning_effort="%s"' % os.environ.get("CODEX_EFFORT", "low")]
    if os.environ.get("CODEX_MODEL"):
        cmd += ["--model", os.environ["CODEX_MODEL"]]
    try:
        r = subprocess.run(cmd + ["-"], input=prompt, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=420)
        out = (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return "", "시간 초과"
    try:
        ans = open(last, encoding="utf-8").read()
    except OSError:
        ans = ""
    finally:
        try:
            os.unlink(last)
        except OSError:
            pass
    return ans, out[-300:]


def verified(u, pdf_only=False):
    """주소를 직접 받아 본다 — PDF 이거나 질의응답 표지가 있는 HTML 이어야 한다."""
    if not re.match(r"https?://", u or ""):
        return False
    try:
        raw = S.mi.get_bytes(u, timeout=40)
    except Exception:                                       # noqa: BLE001
        return False
    if not raw or len(raw) < 800:
        return False
    if raw[:5] == b"%PDF-":
        return True
    if pdf_only:
        return False
    t = raw[:400000].decode("utf-8", "ignore")
    return bool(re.search(r"質疑|Ｑ\s*＆\s*Ａ|Q\s*&(?:amp;)?\s*A|質問|一問一答", t))


def main():
    only = [a for a in sys.argv[1:] if re.fullmatch(r"[0-9A-Z]{4}", a)]
    try:
        db = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        db = {}
    db.setdefault("seed", {})
    db.setdefault("tried", {})
    rec = S.load()
    codes, names, _ann, _fym = S.targets(date.today())
    if only:
        todo = only
    else:
        todo = []
        for c in codes:
            if not S.in_shard(c) or (S.B2C_ONLY and c not in S.B2C) or rec["docs"].get(c) or (db["seed"].get(c) or {}).get("qa"):
                continue
            t = db["tried"].get(c) or ""
            if t.endswith("|" + PV) and (date.today() - date.fromisoformat(t[:10])).days < RETRY_DAYS:
                continue
            todo.append(c)
    print(f"IR 주소 찾기(에이전트): {len(todo)}곳")
    lock, t0, cnt = threading.Lock(), time.time(), {"ok": 0, "n": 0}

    def one(c):
        if time.time() - t0 > SECS:
            return
        home = rec["homes"].get(c) or ""
        ans, tail = agent(PROMPT.format(name=names.get(c, c), code=c, home=home or "모름"))
        m = re.search(r"\{.*\}", ans or "", re.S)
        try:
            j = json.loads(m.group(0)) if m else {}
        except ValueError:
            j = {}
        qa = [x for x in (j.get("qa") or [])[:12] if isinstance(x, dict) and verified(x.get("url"))]
        pages = [p for p in (j.get("pages") or [])[:4] if isinstance(p, str) and re.match(r"https?://", p)]
        pres = [x for x in (j.get("pres") or [])[:6] if isinstance(x, dict) and verified(x.get("url"), pdf_only=True)]
        with lock:
            cnt["n"] += 1
            db["tried"][c] = date.today().isoformat() + "|" + PV
            row = lambda x: {"url": x["url"], "label": str(x.get("label") or "")[:120], "date": str(x.get("date") or "")[:10]}
            if qa or pages or pres:
                db["seed"][c] = {"pages": pages, "qa": [row(x) for x in qa], "pres": [row(x) for x in pres]}
                cnt["ok"] += 1
        print(f"  {c} {names.get(c, '')[:12]}: 자료 {len(qa)} · 설명자료 {len(pres)} · 페이지 {len(pages)}" + ("" if (qa or pages or pres or ans) else f" ({tail[-120:]!r})"))
        if only:
            print(ans[:1500])

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))
    OUT.write_text(json.dumps(db, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    print(f"IR 주소 찾기: 물어본 {cnt['n']} · 찾은 {cnt['ok']} · {int(time.time() - t0)}초")


if __name__ == "__main__":
    main()
