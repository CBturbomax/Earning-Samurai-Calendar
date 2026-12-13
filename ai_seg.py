# -*- coding: utf-8 -*-
"""AI(Claude Code `claude -p`)로 실적 보도자료의 사업부 표를 읽는다 — **규칙으로 못 읽은 것만**, **검산을 통과한 것만**.

회원님(11/02): "AI 를 넣으면 회사마다 제각각인 공시도 알아서 읽는다 — API 말고 구독 CLI 로." 규칙 수집기
(`scrape_seg_pr.py`)는 우리가 가진 부문 이름·전년 값으로 표를 맞춰 읽는데, 이름이 다르거나(마이크로소프트·아마존·
테슬라·마스터카드) 표가 두 겹이면 못 읽는다. 그 회사들만 여기로 온다.

**AI 가 준 숫자를 믿지 않는다 — 우리가 가진 숫자와 맞을 때만 싣는다.**
  1. AI 에게 이번 분기와 **전년 같은 분기** 값을 같이 달라고 한다.
  2. 전년 값이 우리가 가진 SEC 공식 부문 값과 **0.6% 안에서** 맞는 부문이 둘 이상이고 큰 부문(전년 합의 95%)을
     덮어야 한다 — 열을 잘못 읽었으면 여기서 걸린다.
  3. 이번 분기 '부문 합 ÷ 총매출' 비가 전년 분기 비와 3% 안이어야 한다(규칙 수집기와 같은 잣대).
  안 맞으면 안 싣는다. 틀린 칸보다 빈칸이 낫다 — 10-Q 가 나오면 벌크·edgar 가 채운다.

**한 번 물은 공시는 다시 묻지 않는다**(`asked` 에 접수번호). 구독 한도에 걸리면 그 자리에서 멈추고 로그에 적는다 —
예전 자동 번역(Routine)이 한도에 걸린 채 닷새를 조용히 헛돈 일을 되풀이하지 않는다.

키: GitHub Secrets 의 `CLAUDE_CODE_OAUTH_TOKEN`(회원님 PC 에서 `claude setup-token` 으로 만든다). 없으면 아무것도 안 한다.

    python ai_seg.py              # 대상 전부(시간 예산 안에서)
    python ai_seg.py MSFT AMZN    # 몇 종목만, 무엇을 물었고 무엇이 돌아왔는지 찍는다
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pr_table as pt
import scrape_live_us as lu
import scrape_pr_us as pr
import scrape_seg_pr as sp

HERE = Path(__file__).parent
OUT = HERE / "data" / "segments_aipr.json"
SECS = int(os.environ.get("AISEG_SECS", "1200"))
PER_CALL = int(os.environ.get("AISEG_TIMEOUT", "240"))
WORKERS = int(os.environ.get("AISEG_WORKERS", "4"))   # 동시에 묻는 수 — 실적 시즌 한 실행에 40곳으로는 517곳을 못 따라간다
MAX_CALLS = int(os.environ.get("AISEG_MAX", "160"))       # 한 실행에 묻는 횟수 — 구독 한도를 아낀다
# 403·401 도 멈춤 신호다(11/05 밤: 동시 24건으로 늘렸더니 Codex 가 '403 Forbidden' 으로 전부 거절했는데, 한도로 안 보고
# 공시마다 다시 두드려 세 실행(1시간 반)을 0건으로 헛돌았다). 멈추면 25분 쉬고 다시 — 한도가 풀리면 저절로 잇는다.
LIMIT_HINT = re.compile(r"usage limit|rate limit|rate_limit|limit reached|quota|try again later|overloaded|403 Forbidden|401 Unauthorized|"
                        r'"api_error_status":\s*(429|529)', re.I)


class Limited(Exception):
    """구독 한도·과부하 — 이번 실행은 여기서 멈춘다."""


USED = {"n": 0, "in": 0, "out": 0}                  # 이번 실행에 쓴 토큰 — 끝에 찍는다
ENGINE = os.environ.get("AI_ENGINE", "claude")       # claude | codex — 구독 한도를 여러 계정에 나눠 쓴다


def codex(prompt):
    """`codex exec` 한 번(ChatGPT 구독 한도) -> 답 글자. 프롬프트는 표준입력으로(길어서), 답은 마지막 메시지 파일로."""
    with tempfile.NamedTemporaryFile("r", suffix=".txt", delete=False) as f:
        last = f.name
    cmd = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--color", "never",
           "--output-last-message", last]
    cmd += ["-c", 'model_reasoning_effort="%s"' % os.environ.get("CODEX_EFFORT", "low")]   # 표 읽기엔 깊게 생각할 필요 없다 — 한도 아끼기
    if os.environ.get("CODEX_MODEL"):
        cmd += ["--model", os.environ["CODEX_MODEL"]]
    r = subprocess.run(cmd + ["-"], input=prompt, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=PER_CALL)
    out = (r.stdout or "") + (r.stderr or "")
    try:
        ans = open(last, encoding="utf-8").read()
    except OSError:
        ans = ""
    finally:
        try:
            os.unlink(last)
        except OSError:
            pass
    if r.returncode != 0 or not ans.strip():
        if LIMIT_HINT.search(out):
            raise Limited(out[-300:])
        # 꼬리는 되읊은 프롬프트라 까닭이 안 보였다(11/10) — 오류 줄만 골라 적는다
        errs = [l.strip()[:200] for l in out.splitlines() if re.match(r"\s*(\[?\d{4}-\d\d-\d\dT[^ ]* )?(ERROR|Error|error|WARN|stream error|unexpected status)", l)]
        why = " ‖ ".join(errs[-3:]) or out[:200]
        if re.search(r"(?i)401|unauthorized|refresh|sign in|log ?in|expired|403|forbidden|out of credits|add credits", why):
            raise Limited("codex 로그인·권한·크레딧: " + why[:260])     # 로그인이 풀렸으면 한 건씩 계속 실패하지 말고 멈춘다
        raise RuntimeError(f"codex 실패 {r.returncode}: {why[:300]}")
    m = re.search(r"tokens used\D{0,5}([\d,]+)", out, re.I)
    if m:
        USED["in"] += int(m.group(1).replace(",", ""))
    USED["n"] += 1
    return ans


_TRIED = set()
# 1번 계정이 한도 근접이면 모든 수집이 2번으로 시작한다(12/13 회원님 "그 사이 2번으로, 풀리면 다시 1번").
# 저장소 맨 위 claude_acct.txt 가 '2' 면 2번 토큰으로 바꾸고 1번은 다시 쓰지 않는다. 풀렸는지는 claude_acct.yml 이 1번에 한 번 물어 보고 '1' 로 되돌린다.
try:
    _ACCT = (Path(__file__).resolve().parent / "claude_acct.txt").read_text().strip()
except OSError:
    _ACCT = "1"
if (os.environ.get("CLAUDE_ACCT") or _ACCT) == "2" and os.environ.get("TOK2"):
    os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = os.environ["TOK2"]
    _TRIED.add("claude1")


def _cur_engine():
    if ENGINE == "codex":
        return "codex"
    tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    return "claude2" if tok and tok == os.environ.get("TOK2") else "claude1"


def _switch(why):
    """**막히면 다음 엔진으로**(11/22 회원님: "Codex 만료되든 말든 안 되면 클로드 1·2번으로 옮겨야지").
    Codex 로그인이 죽었거나 한 계정 한도가 차면 Claude 1번 → 2번 → Codex 차례로 넘어간다. 다 막히면 그때 멈춘다(추가 결제는 여전히 안 한다)."""
    global ENGINE
    _TRIED.add(_cur_engine())
    toks = {"claude1": os.environ.get("TOK1") or "", "claude2": os.environ.get("TOK2") or ""}
    if not any(toks.values()) and os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        toks["claude1"] = os.environ["CLAUDE_CODE_OAUTH_TOKEN"]
    has_codex = (Path.home() / ".codex" / "auth.json").exists() or bool(os.environ.get("CODEX_AUTH_JSON"))
    for e in ("claude1", "claude2", "codex"):
        if e in _TRIED or (e != "codex" and not toks[e]) or (e == "codex" and not has_codex):
            continue
        if e == "codex":
            auth = Path.home() / ".codex" / "auth.json"
            if not auth.exists():
                auth.parent.mkdir(parents=True, exist_ok=True)
                auth.write_text(os.environ["CODEX_AUTH_JSON"], encoding="utf-8")
            cli, pkg = "codex", "@openai/codex"
        else:
            os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = toks[e]
            cli, pkg = "claude", "@anthropic-ai/claude-code"
        if not shutil.which(cli):
            subprocess.run(["npm", "install", "-g", pkg], capture_output=True, timeout=300)
            if not shutil.which(cli):
                _TRIED.add(e)
                continue
        ENGINE = "codex" if e == "codex" else "claude"
        print(f"  ↪ 엔진 바꿈 → {e} (앞 엔진: {why[:140]})", flush=True)
        return True
    return False


def claude(prompt):
    """AI 한 번 묻기. 지금 엔진이 막히면(로그인 만료·한도) 다음 엔진으로 넘어가 다시 묻는다 — 다 막히면 Limited."""
    while True:
        try:
            return _codex_or_claude(prompt)
        except Limited as e:
            if not _switch(str(e)):
                raise


def _codex_or_claude(prompt):
    """`claude -p` 한 번 -> 답 글자. 도구는 안 쓴다(글만 읽고 JSON 을 쓴다). AI_ENGINE=codex 면 codex 로."""
    if ENGINE == "codex":
        return codex(prompt)
    # 아끼기: 도구·MCP·스킬을 다 끄고 시스템 프롬프트를 한 줄로 — 매 호출 붙던 기본 안내문(수만 토큰)을 안 보낸다
    return claude_cli(["-p", prompt, "--max-turns", "1", "--tools", "",
                       "--system-prompt", "You read financial filings and reply with JSON only."], PER_CALL)


import threading
_GL = threading.Lock()


def _guard(line, who0):
    """**한도에 닿기 전에 계정을 넘긴다**(12/13 회원님: "1번은 자동 충전이라 한도 터치만 해도 넘어가게").
    stream-json 의 rate_limit_event 가 'allowed' 가 아니거나(allowed_warning·rejected) 추가 사용(overage)으로 넘어가면
    지금 계정을 '써 봤다'로 찍고 다음 엔진(1번 → 2번 → Codex)으로 바꾼다. 이번 답은 그대로 쓴다."""
    if '"rate_limit' not in line:
        return
    try:
        o = json.loads(line)
    except ValueError:
        return
    info = o.get("rate_limit_info") or {}
    st = str(info.get("status") or "")
    # 창(5시간·7일)마다 쓴 비율 — CLAUDE_SWITCH_AT(기본 0.9) 넘으면 '한도 터치'로 본다(12/13 실측 모양:
    # {"status":"allowed","isUsingOverage":false,"unifiedWindows":{"seven_day":{"utilization":0.21,...}}})
    ut = max([float((w or {}).get("utilization") or 0) for w in (info.get("unifiedWindows") or {}).values()] + [0])
    if ut >= float(os.environ.get("CLAUDE_SWITCH_AT", "0.9")):
        st = st if st and st != "allowed" else f"사용 {ut:.0%}"
    if info.get("isUsingOverage") or (st and st != "allowed"):
        with _GL:
            if who0 in _TRIED or _cur_engine() != who0:     # 다른 일꾼이 이미 넘겼다 — 새 계정을 잘못 찍지 않게
                return
            _guard_switch(who0, st, info)


def _guard_switch(who, st, info):
    if True:
        ra = info.get("resetsAt")
        try:
            ra = time.strftime(" · 풀림 %m/%d %H:%MZ", time.gmtime(int(ra))) if ra else ""
        except (TypeError, ValueError):
            ra = ""
        msg = f"⚠️ {who} 한도 근접({st or 'overage'} · {info.get('rateLimitType') or ''}{ra}) — 자동 충전 전에 다음 계정으로"
        print("  " + msg, flush=True)
        try:
            Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a").write(msg + "\n")
        except (KeyError, OSError):
            pass
        _switch(msg)


def claude_cli(args, timeout):
    """`claude` 한 번(stream-json) -> 마지막 답 글자. 한도 알림(rate_limit_event)을 보고 계정을 미리 넘긴다(_guard)."""
    cmd = ["claude"] + args + ["--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--disable-slash-commands"]
    if os.environ.get("AI_MODEL"):                       # 표 읽기는 가벼운 모델로도 된다 — 구독 한도를 아낀다
        cmd += ["--model", os.environ["AI_MODEL"]]
    # cwd 를 저장소 밖으로 — 저장소 안에서 부르면 CLAUDE.md(14만 자 ≈ 7만 토큰)가 매 호출 따라붙었다(11/02 실측)
    who0 = _cur_engine()
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir(),
                       capture_output=True, text=True, timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    j = None
    for line in (r.stdout or "").splitlines():
        _guard(line, who0)
        if '"result"' in line:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict) and o.get("type") == "result":
                j = o
    if j is None:
        if LIMIT_HINT.search(out):
            raise Limited(out[-300:])
        raise RuntimeError(f"claude 실패 {r.returncode}: {out[-300:]}")
    if j.get("is_error"):
        if LIMIT_HINT.search(str(j.get("result"))):
            raise Limited(str(j.get("result"))[:300])
        raise RuntimeError(str(j.get("result"))[:300])
    u = j.get("usage") or {}
    USED["in"] += (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
    USED["out"] += u.get("output_tokens") or 0
    USED["n"] += 1
    return j.get("result") or ""


def run_guarded(cmd, input=None, cwd=None, timeout=600):
    """`claude -p ... --output-format json` 을 그대로 받아 한도 감시(_guard)를 붙여 돌린다(12/13 회원님 "다른 스크립트에도").
    돌려주는 모양은 subprocess.run 과 같다 — stdout 은 json 출력과 같은 마지막 result 한 줄이라 json.loads(r.stdout) 가 그대로 된다."""
    cmd = list(cmd)
    if "--output-format" in cmd:
        i = cmd.index("--output-format")
        cmd[i + 1] = "stream-json"
    else:
        cmd += ["--output-format", "stream-json"]
    if "--verbose" not in cmd:
        cmd.append("--verbose")
    who0 = _cur_engine()
    r = subprocess.run(cmd, input=input, cwd=cwd or tempfile.gettempdir(), capture_output=True, text=True, timeout=timeout)
    res = ""
    for line in (r.stdout or "").splitlines():
        _guard(line, who0)
        if '"result"' in line:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict) and o.get("type") == "result":
                res = line
    return subprocess.CompletedProcess(r.args, r.returncode, res or (r.stdout or "")[-2000:], r.stderr)   # 답이 없으면 원문 꼬리(한도 문구 찾기용)


def tables_text(raw, names, limit=24000):
    """보도자료 HTML -> 사업부 표로 보이는 표만 글로(행마다 '이름 | 숫자…'). 프롬프트를 짧게 — 한도를 아낀다."""
    keys = [sp.key(n) for n in names]
    out = []
    for t in pt.tables(raw):
        rows = [" | ".join(str(c) for c in r if str(c).strip()) for r in t]
        blob = " ".join(rows).lower()
        hit = sum(1 for k in keys if k and k[:8] in re.sub(r"[^a-z0-9]", "", blob))
        if hit >= 1 or re.search(r"segment|revenue by|revenues by|disaggregat", blob):
            out.append("\n".join(rows))
    txt = "\n\n=== TABLE ===\n".join(out)
    return txt[:limit]


PROMPT = """You are reading a US company's quarterly earnings press release (8-K exhibit 99). Below are its tables.

Company: {sym}. The quarter that just ended on {end} (call it CURRENT). The same quarter one year earlier ended about {pend} (call it PRIOR).
Our segment names (from SEC filings): {names}

Task: for EACH of our segment names, find that segment's REVENUE for the CURRENT quarter and for the PRIOR-year quarter
(three months only — never year-to-date / nine-month / annual columns). Match names even if the release words them
differently (e.g. "Intelligent Cloud" may appear as "Intelligent Cloud revenue"). Use the units stated in the table and
convert to plain US dollars (e.g. "$ in millions" 1,234 -> 1234000000). If a segment is not in the tables, omit it.
Do not compute or estimate anything that is not printed.

Answer with ONLY a JSON object, no prose:
{{"unit_note": "...", "segments": [{{"name": "<one of our names>", "current": <number>, "prior": <number>}}]}}

TABLES:
{tables}
"""


def ask(sym, raw, rec, last, pend):
    txt = tables_text(raw, rec["names"])
    if not txt:
        return None, "표 없음"
    ans = claude(PROMPT.format(sym=sym, end=last["end"], pend=pend, names=json.dumps(rec["names"]), tables=txt))
    m = re.search(r"\{.*\}", ans, re.S)
    if not m:
        return None, "JSON 없음"
    try:
        j = json.loads(m.group(0))
    except ValueError:
        return None, "JSON 깨짐"
    return j.get("segments") or [], None


def check(segs, prior, tot_now, tot_prior):
    """AI 답 -> {부문: 이번 분기 값} 또는 (None, 까닭). 규칙 수집기 read() 와 같은 잣대."""
    want = [n for n, v in prior.items() if v]

    def _num(x):
        """'$30,897' · '(1,234)' · '30.9' 처럼 글자로 온 숫자도 읽는다(11/04 — 전년 0개 탈락의 다수)."""
        if isinstance(x, (int, float)):
            return float(x)
        if isinstance(x, str):
            t = x.strip().replace(",", "").replace("$", "").replace(" ", "")
            neg = t.startswith("(") and t.endswith(")")
            t = t.strip("()")
            try:
                return -float(t) if neg else float(t)
            except ValueError:
                return None
        return None
    keyn = {sp.key(n): n for n in prior}
    got = {}
    for s0 in segs:
        if not isinstance(s0, dict):
            continue
        n = s0.get("name")
        n = n if n in prior else keyn.get(sp.key(n or ""))       # 대소문자·띄어쓰기만 다른 이름
        if not n:
            continue
        g = {"prior": _num(s0.get("prior", s0.get("prior_year"))), "current": _num(s0.get("current"))}
        got[n] = g
    # 단위 맞춤(11/04): AI 가 '백만 달러' 표를 달러로 안 바꾸고 1,234 그대로 주는 일이 잦아 전년 값이
    # 하나도 안 맞고 통째로 떨어졌다(40곳 물어 5곳 통과). 1·천·백만·십억 배 중 전년 값이 가장 많이 맞는 배수를
    # 이번·전년 둘 다에 똑같이 곱한다 — 맞춤의 근거가 SEC 전년 값이라 지어내는 것이 아니다.
    def _hits(k):
        return sum(1 for n in want if n in got and isinstance(got[n].get("prior"), (int, float))
                   and abs(got[n]["prior"] * k - prior[n]) <= abs(prior[n]) * 0.006)
    k = max((1, 1e3, 1e6, 1e9), key=_hits)
    if k != 1 and _hits(k) > _hits(1):
        for g in got.values():
            for f in ("prior", "current"):
                if isinstance(g.get(f), (int, float)):
                    g[f] = g[f] * k
    ok = [n for n in want if n in got and isinstance(got[n].get("prior"), (int, float))
          and abs(got[n]["prior"] - prior[n]) <= abs(prior[n]) * 0.006]
    if len(ok) < 2:
        return None, f"전년 값이 맞는 부문 {len(ok)}개"
    big = sum(abs(prior[n]) for n in want)
    if sum(abs(prior[n]) for n in ok) < big * 0.95:
        return None, "큰 부문이 안 맞는다"
    vals = {n: float(got[n]["current"]) for n in ok if isinstance(got[n].get("current"), (int, float))
            and got[n]["current"] > 0}
    if len(vals) != len(ok):
        return None, "이번 분기 값이 빈 부문"
    r_now = sum(vals.values()) / tot_now
    r_pri = sum(prior[n] for n in ok) / tot_prior
    if abs(r_now / r_pri - 1) > 0.03:
        return None, f"부문 합÷총매출 비가 안 맞다 {r_now:.3f}/{r_pri:.3f}"
    return vals, None


def main():
    only = [a.upper() for a in sys.argv[1:]]
    if ENGINE == "codex":
        if not shutil.which("codex"):
            print("codex CLI 가 없다 — 아무것도 안 한다.")
            return
    elif not shutil.which("claude") or not (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY")):
        print("claude CLI 나 CLAUDE_CODE_OAUTH_TOKEN 이 없다 — 아무것도 안 한다.")
        return
    srcs = [sp.load("segments_sec.json"), sp.load("segments_edgar.json"), sp.load("segments_fpi.json"),
            sp.load("segments.json"), sp.load("segments_pr.json")]
    fin = sp.load("financials.json")
    try:
        db = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        db = {}
    st = db.setdefault("stocks", {})
    asked = db.setdefault("asked", {})
    if db.get("v") != 3:                                     # 1: 단위 안 맞춤 · 2: 글자로 온 숫자를 못 읽음 — 떨어진 공시를 다시 묻는다
        asked.clear(); db["v"] = 3
    cik_of = lu.cik_map_cached()
    # 이번 주 발표 회사가 먼저(11/04 회원님: "이번주 실적발표 회사들 다 점검") — 그다음 시총
    recent = {}
    try:
        eu = json.loads((HERE / "data" / "earnings_us.json").read_text(encoding="utf-8"))
        lo = (date.today() - timedelta(days=10)).isoformat()
        hi = date.today().isoformat()
        for r in (eu.get("rows") or []):
            if lo <= (r.get("date") or "") <= hi:
                recent[r.get("code")] = max(recent.get(r.get("code"), ""), r["date"])
    except (OSError, ValueError):
        pass
    todo = []
    for sym, f in fin.items():
        sym = sym.replace("us:", "")
        if only and sym not in only:
            continue
        pts = f.get("points") or []
        if f.get("freq") != "Q" or len(pts) < 5 or not pts[-1].get("rev"):
            continue
        last = pts[-1]
        rec = sp.seg_record(sym, srcs)
        if not rec:
            continue
        ends = [p[0] for p in rec["pts"]] + [p[0] for p in (st.get(sym) or {}).get("pts", [])]
        if any(abs((date.fromisoformat(e) - date.fromisoformat(last["end"])).days) <= 12 for e in ends
               if re.match(r"\d{4}-\d\d-\d\d$", str(e))):
            continue                                        # 그 분기 부문이 이미 있다(규칙·SEC 가 읽었다)
        todo.append((0 if sym in recent else 1, -(f.get("cap") or 0), sym, last, rec))
    todo.sort(key=lambda x: x[:2])
    print(f"AI 부문 판독 대상 {len(todo)}종목 (규칙으로 못 읽은 것 · 이번 주 발표 {sum(1 for t in todo if not t[0])})")
    import threading
    from concurrent.futures import ThreadPoolExecutor
    lock = threading.Lock()
    t0 = time.time()
    cnt = {"calls": 0, "got": 0, "stop": False}

    def one(item):
        _p, _c, sym, last, rec = item
        with lock:
            if cnt["stop"] or (not only and (time.time() - t0 > SECS or cnt["calls"] >= MAX_CALLS)):
                return
        cik = cik_of.get(sym) or cik_of.get(sym.replace(".", "-"))
        if not cik:
            return
        try:
            hit = pr.latest_earnings_8k(int(cik))
        except Exception as e:                              # noqa: BLE001
            print(f"  ! {sym} 8-K 목록 {e!r}"[:140])
            return
        if not hit or asked.get(sym) == hit[0]:
            return
        raw = lu.ex99_html(int(cik), hit[0])
        if not raw:
            return
        pend = (date.fromisoformat(last["end"]) - timedelta(days=365)).isoformat()
        prior = {n: sp.value_at(srcs, sym, pend, n) for n in rec["names"]}
        fp = [p for p in (fin.get(sym) or fin.get("us:" + sym))["points"] if p.get("rev")
              and abs((date.fromisoformat(p["end"]) - date.fromisoformat(pend)).days) <= 12]
        if not fp or sum(1 for v in prior.values() if v) < 2:
            return
        with lock:
            if cnt["stop"] or (not only and cnt["calls"] >= MAX_CALLS):
                return
            cnt["calls"] += 1
        try:
            segs, why = ask(sym, raw, rec, last, pend)
        except Limited as e:
            print(f"  ! 구독 한도·과부하 — 이번 실행은 여기서 멈춘다: {e}")
            with lock:
                db["limited"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
                cnt["stop"] = True
            return
        except Exception as e:                              # noqa: BLE001
            print(f"  ! {sym} {e!r}"[:200])
            return
        with lock:
            asked[sym] = hit[0]
        if segs is None:
            print(f"  {sym} 못 읽음: {why}")
            return
        vals, why = check(segs, prior, last["rev"], fp[0]["rev"])
        if only:
            print(sym, json.dumps(segs, ensure_ascii=False)[:600])
        if not vals:
            print(f"  {sym} 검산 탈락: {why} | 우리 전년 {json.dumps({k: v for k, v in list(prior.items())[:3]})} | AI {json.dumps(segs[:3], ensure_ascii=False)}"[:600])
            return
        names = [n for n in rec["names"] if n in vals]
        with lock:
            old = st.get(sym) if (st.get(sym) or {}).get("names") == names else {"names": names, "pts": []}
            old["pts"] = [p for p in old.get("pts", []) if p[0] != last["end"]] + [[last["end"]] + [vals[n] for n in names]]
            old["acc"], old["axis"] = hit[0], rec.get("axis")
            st[sym] = old
            cnt["got"] += 1
        print(f"  ✓ {sym} {last['end']} " + " · ".join(f"{n} {vals[n]/1e9:.2f}B" for n in names))

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))
    calls, got = cnt["calls"], cnt["got"]
    more = calls >= MAX_CALLS or time.time() - t0 > SECS      # 다 못 봤다 — 워크플로가 이어달리기를 건다
    print(f"이어달리기 {'필요' if more and not cnt['stop'] else '없음'}")
    try:
        Path(os.environ.get("GITHUB_OUTPUT", "/dev/null")).open("a").write(f"more={1 if more and not cnt['stop'] else 0}\n")
    except OSError:
        pass
    db["count"] = len(st)
    db["ts"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"AI 부문 판독: 물어본 {calls} · 검산 통과 {got} · 대상 {len(todo)}")


if __name__ == "__main__":
    main()
