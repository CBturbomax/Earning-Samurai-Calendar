"""회사가 실적을 내며 한 설명 -> '왜 이렇게 나왔나' 쉬운 한국어 몇 줄.

회원님(10/29): "숫자는 차트로 판단할 거고, 글자로는 왜 잘됐는지 회사가 설명하는 것들을
가독성 좋게 쉬운 말로 딱 간결하게."

원문은 이미 받는 자리에서 꺼낸다 — 미국 8-K EX-99 보도자료, 일본 결산단신 첨부의
経営成績に関する説明(scrape_fin_jp.read_narrative), 홍콩 실적 공시 PDF(pdftext).
옮기는 것은 LLM 이다. 키는 Railway 변수로만 받고, 먼저 있는 것을 쓴다:
  CLAUDE_CODE_OAUTH_TOKEN (회원님 Claude Max — `claude setup-token`, Claude Code 를 불러 쓴다)
  ANTHROPIC_API_KEY · OPENROUTER_API_KEY (기존 봇이 쓰던 것).
키가 없거나 실패하면 None — 알림은 설명 없이 그대로 나간다(늦추지 않는다).
"""
import html
import json
import tempfile          # _ask 가 모듈 머리에서 쓴다 — 빠져서 11/22 까지 Claude 호출이 전부 NameError 로 죽었다(월차 AI 판독·요약)
import os
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.request

OR_KEY = os.environ.get("OPENROUTER_API_KEY", "")
AN_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CC_TOKEN = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
# **계정을 여럿 돌린다**(회원님 11/03: "클로드 그 계정 말고도 이 계정이랑 GPT 도 달아줬잖아"). 한 계정이 한도에 걸리면 한 시간 쉬게 하고
# 다음 계정 → Codex(ChatGPT 구독) → API 키 순. Railway 변수: CLAUDE_CODE_OAUTH_TOKEN · CLAUDE_CODE_OAUTH_TOKEN_2 · CODEX_AUTH_JSON.
CC_TOKENS = list(dict.fromkeys(t for t in (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN_1", ""), CC_TOKEN,
                                           os.environ.get("CLAUDE_CODE_OAUTH_TOKEN_2", "")) if t))
_REST = {}                                         # 토큰(또는 'codex') -> 이때까지 쉰다(time.time())
CODEX_AUTH = os.environ.get("CODEX_AUTH_JSON", "")
if CODEX_AUTH:
    try:
        _cd = os.path.expanduser("~/.codex")
        os.makedirs(_cd, exist_ok=True)
        with open(os.path.join(_cd, "auth.json"), "w", encoding="utf-8") as _f:
            _f.write(CODEX_AUTH)
        os.chmod(os.path.join(_cd, "auth.json"), 0o600)
    except OSError:
        pass
_LIMIT = re.compile(r"limit|429|529|rate|quota|exceeded|usage", re.I)
CC_MODEL = os.environ.get("CLAUDE_MODEL", "opus")       # 12/22 실측(나이키 보도자료 세 번씩): 하이쿠 23~29초 · 이것 8초
OR_MODEL = os.environ.get("LLM_MODEL", "google/gemini-3-flash-preview")
AN_MODEL = os.environ.get("LLM_MODEL_ANTHROPIC", "claude-haiku-5-5")
LOG = print
LIMIT = 24000                                      # 원문 글자 수 — 길면 느리고 비싸다

SYSTEM = """너는 실적 발표 자료를 읽고 '실적이 왜 이렇게 나왔는지'를 한국 투자자에게 쉬운 말로 짚어 주는 사람이다.

절대 규칙:
- 자료에 회사가 직접 쓴 이유만 쓴다. 추측·일반론·덕담 금지. 근거가 없으면 빈 배열.
- 숫자는 자료에 나온 것만. 직접 계산하지 않는다. 매출·이익 금액을 되읊지 않는다(차트에 있다).
- "매출이 늘어서 이익이 늘었다" 같은 동어반복, 회사의 다짐·방침은 이유가 아니다.
- 한 줄 40자 안팎, 쉬운 한국어. 한자어를 소리 나는 대로 옮기지 말고 한국에서 쓰는 말로
  (堅調→호조, 価格転嫁→가격 인상 반영, 円安→엔화 약세, 不採算→적자 사업).
- 숫자는 한국식으로 옮긴다: 76億４千５百万円 -> 76.5억 엔, 107,322,446천 위안 -> 1,073억 위안, $580.8M -> 5.8억 달러.
  일본어·한자 단위(億·千·百万円)를 남기지 않는다. 퍼센트는 소수 첫째 자리까지.
- 제품·지역·고객처럼 구체적인 것을 우선한다(예: "AI 서버용 수요 급증으로 데이터센터 매출 2배").

JSON 으로만 답한다: {"key": "자료에 적힌 이번 기간 핵심 숫자 한 줄 — 매출·영업이익(또는 순이익)과 전년 대비 %를 자료 표기 그대로 통화 단위 붙여(예: 매출 120.5억 위안(+35%) · 순이익 18.2억 위안(+52%)). 자료에 없으면 빈 문자열", "why": [최대 3줄 — 실적을 움직인 이유], "watch": [최대 2줄 — 일회성·환율·감익 부문·가이던스 하향 등 주의할 점], "gstat": "회사 연간 가이던스(실적 전망)가 직전 전망 대비 어떻게 됐는지 한 단어 — 상향 / 하향 / 유지 / 엇갈림(항목마다 방향이 다름) / 첫 제시 / 철회. 원문에 전망 언급이 없으면 빈 문자열", "guide": [가이던스 최대 2줄(없으면 []) — 숫자 나열이 아니라 **무엇이 얼마나 바뀌었는지**(예: 매출 전망 3,800억→4,000억 엔으로 상향, 이익 전망은 그대로). 바뀐 이유가 적혀 있으면 덧붙인다], "fyg": 회사가 이번 자료에서 낸 **연간(회계연도) 실적 전망 숫자** — {"fy_end": "그 회계연도가 끝나는 달 YYYY-MM", "rev": [하한, 상한] 매출, "op": [하한, 상한] 영업이익, "eps": [하한, 상한] 주당순이익(회사가 앞세운 기준 — 조정 EPS 를 앞세우면 그것)}. 금액은 통화 1단위로 환산한 숫자(예: $4.2 billion → 4200000000), 점 전망이면 [값, 값], 없는 항목은 null. 분기 전망만 있거나 연간 전망이 없으면 null, "biz": "이 회사가 **실제로 무엇을 만들거나 파는지** 한 줄(25자 안팎). 제품·서비스 이름을 구체적으로 — '화학 공업 영위'·'종합 솔루션' 같은 추상어 금지— 가장 구체적인 제품 이름까지(예: '반도체 장비'가 아니라 'HBM용 TC 본더', '부품'이 아니라 '화장품 용기 펌프')", "segs": [자료의 사업부문(세그먼트)별 또는 제품·지역별 매출 표가 있으면 이번 기간 값을 표에서 그대로 — {"n": 부문 이름(쉬운 한국어), "v": 숫자(표에 적힌 그대로, 단위 변환 없이 — 분기 단독(3개월) 값이 표에 있으면 그것을, 없으면 누계를 쓰고 basis 에 그렇게 적는다), "y": 전년 같은 기간 대비 %(표의 전년 칸으로 계산하거나 적힌 값, 모르면 null), "p": 표에 적힌 전년 같은 기간 값(v 와 같은 단위·같은 길이의 기간, 표에 없으면 null)}. 합계·조정·소거 줄은 빼고 최대 8개. 표가 없으면 []], "unit": "segs 숫자의 단위(예: 백만 엔, 백만 달러, 천 위안)", "scale": segs 숫자에 곱하면 통화 1단위가 되는 수(백만이면 1000000, 천이면 1000, 그대로면 1), "basis": "segs 기간(예: 3개월, 9개월 누계, 반기)", "segq": [자료(특히 설명자료·투자자 발표자료)에 사업부별 **분기 단독(3개월)** 매출이 여러 분기 나란히 실린 표가 있으면 그 열을 전부 — {"end": "그 분기가 끝난 달 YYYY-MM", "vals": {부문 이름: 숫자(segs 와 같은 단위·scale)}}. 누계·연간 열은 넣지 않는다. 없으면 []], "fin": {"period": "이번 실적 기간(예: 2026년 3분기, 9개월 누계, 상반기)", "unit": "단위(예: 백만 위안)", "rev": [이번, 전년 같은 기간], "op": [이번, 전년] 영업이익(없으면 null), "ni": [이번, 전년] 지배주주 순이익(없으면 null)} — 자료의 손익 표에서 그대로, 없으면 null}

segs 는 표에 적힌 숫자만 옮긴다. 본문 문장 속 숫자를 끌어 모아 표를 지어내지 않는다."""


def _post(url, body, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# AI 요약 프로그램 실행 파일은 280MB(Claude Code 단일 실행 파일) — 한 번 띄우면 그 파일이 통째로 페이지 캐시에 올라가
# Railway 가 메모리로 센다(11/30 /api/memx: file 287MB 중 280MB 가 이것). 쓸 때마다 끝나면 캐시에서 내린다(다음엔 디스크에서 다시 읽는다 — 1초 안팎).
_BIN_DIRS = ("/usr/local/lib/node_modules/@anthropic-ai", "/usr/local/lib/node_modules/@openai",
             "/usr/lib/node_modules/@anthropic-ai", "/usr/lib/node_modules/@openai")


def drop_bin_cache(dirs=_BIN_DIRS, min_size=1 << 20):
    if not hasattr(os, "posix_fadvise"):
        return
    for d in dirs:
        for root, _, files in os.walk(d):
            for fn in files:
                f = os.path.join(root, fn)
                try:
                    if os.path.getsize(f) < min_size:
                        continue
                    fd = os.open(f, os.O_RDONLY)
                    try:
                        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                    finally:
                        os.close(fd)
                except OSError:
                    pass


def _drop_later():
    import threading
    threading.Thread(target=drop_bin_cache, daemon=True).start()


def _codex(user, timeout, sysm=None):
    import tempfile
    with tempfile.NamedTemporaryFile("r", suffix=".txt", delete=False) as f:
        last = f.name
    r = _run_ai(["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--color", "never",
                        "--output-last-message", last, "-c", 'model_reasoning_effort="low"', "-"],
                       input=(sysm or SYSTEM) + "\n\n" + user, capture_output=True, text=True, timeout=timeout, cwd=tempfile.gettempdir())
    try:
        ans = open(last, encoding="utf-8").read()
    except OSError:
        ans = ""
    finally:
        try:
            os.unlink(last)
        except OSError:
            pass
    if r.returncode == 0 and ans.strip():
        return ans
    raise RuntimeError(((r.stderr or "") + (r.stdout or ""))[-300:])


VIA = {"last": ""}


def _ask_plain(prompt, timeout):
    """실적 '왜' 지시문(SYSTEM) 없이 — 월차 표 판독 같은 다른 일에. 계정 돌리기·Codex 넘김은 _ask 와 같다."""
    return _ask(prompt, timeout, system="JSON 으로만 답한다.")


def _run_ai(cmd, **kw):
    try:
        return subprocess.run(cmd, **kw)
    finally:
        _drop_later()


def _cc_read(stdout, tok, i):
    """stream-json 을 읽어 답 글자를 돌려준다. **한도에 닿기 전에 그 계정을 쉬게 한다**(12/13 회원님: 1번은 자동 충전이라
    한도 터치만 해도 넘어가게) — 상태가 allowed 가 아니거나, 추가 사용(overage)이거나, 창 사용률이 90% 를 넘으면 풀릴 때까지 쉰다."""
    res = ""
    for line in (stdout or "").splitlines():
        if '"rate_limit' in line:
            try:
                info = json.loads(line).get("rate_limit_info") or {}
            except ValueError:
                info = {}
            ut = max([float((w or {}).get("utilization") or 0) for w in (info.get("unifiedWindows") or {}).values()] + [0])
            st = str(info.get("status") or "")
            if info.get("isUsingOverage") or (st and st != "allowed") or ut >= float(os.environ.get("CLAUDE_SWITCH_AT", "0.9")):
                until = float(info.get("resetsAt") or 0) or time.time() + 3600
                if _REST.get(tok, 0) < until:
                    LOG(f"⚠️ Claude 계정{i + 1} 한도 근접({st or 'overage'} · 사용 {ut:.0%}) — 풀릴 때까지 다음 계정으로",
                        time.strftime("%m/%d %H:%MZ", time.gmtime(until)))
                _REST[tok] = max(_REST.get(tok, 0), until)
        elif '"result"' in line:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict) and o.get("type") == "result" and not o.get("is_error"):
                res = o.get("result") or ""
    return res


def _ask(user, timeout, system=None):
    sysm = system or SYSTEM
    if shutil.which("claude"):
        for i, tok in enumerate(CC_TOKENS):
            if _REST.get(tok, 0) > time.time():
                continue
            # 도구를 끄고 저장소 밖에서 부른다(11/13): /app 에서 부르면 CLAUDE.md(7만 토큰)가 매번 붙고, 모델이 도구를 쓰려다
            # "Reached max turns (1)" 로 죽었다 — 그때마다 Codex 로 넘어갔는데 Codex 로그인이 만료돼 요약이 통째로 비었다.
            r = _run_ai(["claude", "-p", "--model", CC_MODEL, "--output-format", "stream-json", "--verbose", "--max-turns", "1",
                         "--tools", "", "--strict-mcp-config", "--disable-slash-commands"],
                        input=sysm + "\n\n" + user, capture_output=True, text=True, timeout=timeout,
                        cwd=tempfile.gettempdir(), env={**os.environ, "CLAUDE_CODE_OAUTH_TOKEN": tok})
            out = _cc_read(r.stdout, tok, i)
            if r.returncode == 0 and out.strip():
                VIA["last"] = f"claude{i + 1}"
                return out
            err = (r.stderr or r.stdout)[-300:]
            LOG(f"Claude Code 계정{i + 1} 실패:", r.returncode, err)
            if _LIMIT.search(err):
                _REST[tok] = time.time() + 3600          # 한도 — 한 시간 쉬고 다음 계정으로
    if CODEX_AUTH and shutil.which("codex") and _REST.get("codex", 0) <= time.time():
        try:
            out = _codex(user, timeout, sysm)
            VIA["last"] = "codex"
            return out
        except Exception as e:                       # noqa: BLE001
            LOG("Codex 실패:", repr(e)[-300:])
            if _LIMIT.search(str(e)):
                _REST["codex"] = time.time() + 3600
    if AN_KEY:
        d = _post("https://api.anthropic.com/v1/messages",
                  {"model": AN_MODEL, "max_tokens": 1200, "system": sysm,
                   "messages": [{"role": "user", "content": user}]},
                  {"x-api-key": AN_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                  timeout)
        return "".join(b.get("text", "") for b in d.get("content", []))
    if OR_KEY:
        d = _post("https://openrouter.ai/api/v1/chat/completions",
                  {"model": OR_MODEL, "temperature": 0.1, "max_tokens": 1200,
                   "response_format": {"type": "json_object"},
                   "messages": [{"role": "system", "content": sysm}, {"role": "user", "content": user}]},
                  {"Authorization": f"Bearer {OR_KEY}", "content-type": "application/json"}, timeout)
        return d["choices"][0]["message"]["content"]
    return ""


KANA = re.compile(r"[\u3040-\u30ff\uff66-\uff9f]")
HAN_ONLY = re.compile(r"[\u4e00-\u9fff]{2,}")


def _objs(out):
    """답 속 JSON 객체를 모두 합친다. AI 가 객체를 줄마다 하나씩 주면 '{.*}' 한 번 풀기가 'Extra data' 로 깨져
    (11/28 로그: 10분마다 같은 이름 묶음이 실패 → AI 를 끝없이 다시 불렀다) 아무것도 못 얻었다."""
    d, dec, i = {}, json.JSONDecoder(), 0
    while True:
        j = out.find("{", i)
        if j < 0:
            return d
        try:
            o, i = dec.raw_decode(out, j)
        except ValueError:
            i = j + 1
            continue
        if isinstance(o, dict):
            d.update(o)


def translate_names(names, timeout=60):
    """부문 이름(일·중) -> 쉬운 한국어. 뜻으로 옮긴다(한자음으로 읽지 않는다). 실패하면 {}."""
    if not names or not enabled():
        return {}
    ask = ("다음 사업부문 이름(일본어·중국어·영어)을 한국 애널리스트가 쓰는 자연스러운 한국어로 뜻을 옮겨라. "
           "브랜드·고유명사는 한국에서 쓰는 표기로. 한자를 한국 한자음으로 읽지 말고, "
           "가타카나 외래어는 표준 한국어 외래어로(エナジー→에너지), 事業·セグメント 같은 꼬리는 빼거나 '사업'으로, 14자 안팎. "
           "JSON 객체 {원문: 한국어} 로만 답한다.\n" + json.dumps(names, ensure_ascii=False))
    try:
        d = _objs(_ask(ask, timeout) or "")
    except Exception as e:                                       # noqa: BLE001
        LOG("이름 번역 실패", repr(e)[:200])
        return {}
    return {k: str(v).strip() for k, v in d.items() if k in names and v and not KANA.search(str(v))}


def translate_lines(lines, timeout=40):
    """일본어·한자가 섞인 문장 -> 한국어로만(뜻 그대로, 고유명사도 한국어 표기)."""
    try:
        out = _ask("다음 문장들을 뜻 그대로 쉬운 한국어로만 다시 써라. 일본어·한자를 남기지 말고 고유명사도 한국어로 적는다. "
                   "JSON 객체 {원문: 한국어} 로만 답한다.\n" + json.dumps(lines, ensure_ascii=False), timeout)
        return {k: str(v) for k, v in _objs(out or "").items()}
    except Exception:                                            # noqa: BLE001
        return {}


def enabled():
    return bool(CC_TOKENS or CODEX_AUTH or AN_KEY or OR_KEY)


def rest_left():
    """Claude 계정이 모두 한도로 쉬는 중이면 가장 먼저 풀릴 때까지 남은 초, 아니면 0."""
    return max(0, min((_REST.get(t, 0) for t in CC_TOKENS), default=0) - time.time())


def us_text(raw):
    """보도자료 -> 앞머리(제목·인용·하이라이트) + 사업부 표가 있는 자리. 부문 표는 대개 뒤쪽이다."""
    t = plain(raw)
    head = t[:10000]
    m = re.search(r"(?i)segment|by (product|region|geograph)|revenue by", t[6000:])
    if not m:
        return t[:LIMIT]
    i = 6000 + m.start()
    return head + "\n…\n" + t[max(10000, i - 500):max(10000, i - 500) + 14000]


def plain(raw):
    """HTML -> 글. 표가 길게 늘어진 보도자료라 앞쪽(제목·CEO 인용·하이라이트)만 쓴다."""
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw or "")
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


HK_SEC = re.compile(r"MANAGEMENT DISCUSSION|BUSINESS REVIEW|OPERATIONAL REVIEW|FINANCIAL REVIEW|"
                    r"管理層討論|業務回顧", re.I)


def hk_text(pdf_bytes):
    """홍콩 실적 PDF -> 글. poppler 의 pdftotext 가 우리 표준 라이브러리 판독기보다 훨씬 낫다
    (메이디그룹 PDF 가 우리 것으로는 깨진 기호 1,300자뿐이었다). 없으면 우리 것으로."""
    t = ""
    if shutil.which("pdftotext"):
        try:
            r = subprocess.run(["pdftotext", "-layout", "-l", "40", "-", "-"], input=pdf_bytes,
                               capture_output=True, timeout=30)
            t = r.stdout.decode("utf-8", "replace")
        except Exception as e:                                   # noqa: BLE001
            LOG("pdftotext 실패", repr(e)[:200])
    if len(t.strip()) < 500:
        import pdftext
        t = pdftext.extract_text(pdf_bytes, max_pages=25) or ""
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    m = HK_SEC.search(t, 3000)
    # 앞쪽(실적 요약 표·하이라이트) + 경영진 설명 절 — 숫자와 이유가 둘 다 들어가게.
    return (t[:9000] + "\n…\n" + t[m.start():m.start() + 14000]) if m and m.start() > 9000 else t


def fy_guide(g):
    """{"fy_end", "rev": [lo, hi], …} -> {"fy_end": "YYYY-MM", "rev": 가운데, "op": …, "eps": …} 또는 None."""
    if not isinstance(g, dict) or not re.match(r"\d{4}-\d{2}$", str(g.get("fy_end") or "")):
        return None
    out = {"fy_end": g["fy_end"]}
    for k in ("rev", "op", "eps"):
        v = g.get(k)
        v = v if isinstance(v, list) else [v, v]
        try:
            xs = [float(str(x).replace(",", "")) for x in v if x not in (None, "")]
        except (TypeError, ValueError):
            xs = []
        if xs:
            out[k] = sum(xs) / len(xs)
    return out if len(out) > 1 else None


GUIDE_ASK = ("아래는 한 미국 회사의 실적 보도자료 여러 장에서 전망(Outlook·Guidance) 부분만 떼어 온 것이다. 장마다 [번호 · 날짜] 가 붙어 있다. "
             "각 장에서 회사가 낸 **연간(회계연도) 전망 숫자**만 읽어라 — 분기 전망은 빼고, 연간 전망이 없는 장은 건너뛴다. "
             "EPS 는 장마다 같은 기준(회사가 앞세운 것 — 조정 EPS 를 앞세우면 그것)으로. 금액은 통화 1단위 숫자로(예: $4.2 billion → 4200000000). "
             "점 전망이면 [값, 값], 없는 항목은 null. "
             'JSON 으로만 답한다: {"g": [{"i": 번호, "fy_end": "YYYY-MM", "rev": [하한, 상한], "op": [하한, 상한], "eps": [하한, 상한]}]}\n\n')


def outlook_window(t, n=2500):
    """보도자료에서 전망 문단만 — 'forward-looking' 면책 문단은 피한다."""
    t = t or ""
    for m in re.finditer(r"(?i)\b(outlook|guidance|full[- ]year 20\d\d|fiscal (year )?20\d\d (expectations|outlook))\b", t):
        w = t[max(0, m.start() - 200):m.start() + n]
        if re.search(r"(?i)forward[- ]looking statements", w[:400]) or not re.search(r"\$\s?\d", w):
            continue
        return w
    return ""


def us_guide(name, docs, timeout=150):
    """docs: [(날짜, 보도자료 글)] -> [(날짜, {"fy_end", "rev", "op", "eps"})]."""
    parts = [(d, outlook_window(t)) for d, t in docs]
    parts = [(i, d, w) for i, (d, w) in enumerate(parts) if w]
    if not parts or not enabled():
        return []
    body = "\n\n".join(f"[{i} · {d}]\n{w}" for i, d, w in parts)
    try:
        out = _ask(f"{GUIDE_ASK}회사: {name}\n\n{body[:LIMIT]}", timeout)
        m = re.search(r"\{.*\}", out, re.S)
        rows = (json.loads(m.group(0)) if m else {}).get("g") or []
    except Exception as e:                                       # noqa: BLE001
        LOG("가이던스 이력 실패:", name, repr(e)[:200])
        return []
    got = []
    for r in rows:
        try:
            d = docs[int(r.get("i"))][0]
        except (TypeError, ValueError, IndexError):
            continue
        g = fy_guide(r)
        if g:
            got.append((d, g))
    return got


PRE_ASK = ("아래는 일본 회사의 적시공시(결산단신보다 먼저 내는 실적 속보·업적 예상 수정·예상과 실적의 차이) 원문이다. "
           "JSON 으로만 답한다: {\"what\": \"실적 미리보기\"(이미 끝난 기간의 실적을 미리 알림) 또는 \"가이던스 수정\"(앞으로의 예상만 바꿈), "
           "\"period\": \"숫자가 가리키는 기간을 쉬운 한국어로(예: 2027년 3월기 상반기, 2026년 12월기 연간)\", "
           "\"rows\": [{\"n\": \"매출\"|\"영업이익\"|\"경상이익\"|\"세전이익\"(국제회계기준의 税引前利益)|\"순이익\", \"prev\": 직전 회사 예상(없으면 null), \"now\": 이번 숫자(실적 또는 새 예상). 범위로 낸 예상은 [하한, 상한]}], "
           "\"fy\": 이번 공시로 바뀐 **연간(회계연도) 예상**이 있으면 {\"fy_end\": \"YYYY-MM\", \"rev\": 새 매출 예상, \"op\": 새 영업이익 예상, \"ni\": 새 순이익 예상} 아니면 null, "
           "\"why\": [바뀐 이유를 쉬운 한국어로 최대 3줄]}. "
           "연결 표와 개별(個別) 표가 둘 다 있으면 연결만 쓴다. 연간과 상반기 예상이 둘 다 바뀌었으면 period·rows 는 연간으로 한다. "
           "이미 끝난 기간의 「예상과 실적의 차이」와 앞으로의 「예상 수정」이 한 공시에 같이 있으면 what 은 \"가이던스 수정\", period·rows 는 수정된 예상 표로 한다. "
           "금액은 엔 1단위 숫자로(예: 11,500百万円 → 11500000000). 원문 표에 있는 것만, 지어내지 않는다.\n\n")
_NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def nums_in(rows, text):
    """rows 의 직전·새 숫자가 **모두** 원문에 한 단위(백만 엔·천 엔·억 엔…)로 적혀 있나 — AI 가 틀리게 읽거나 단위를 놓친 것을 거른다.
    12/24: XBRL 정답 212벌로 재니 205벌이 통과한다(나머지는 PDF 글이 깨진 것). **증감액(새 − 직전)도 부호까지** 있어야 한다(범위 예상은 빼고) —
    직전·새를 바꿔 읽거나 △ 를 놓친 것은 이것으로 걸린다(정답 132건은 그대로 지나고, 일부러 바꿔 넣은 132건은 3건만 지난다)."""
    t = unicodedata.normalize("NFKC", text or "")
    flat = re.sub(r"\s", "", t)
    toks = {float(x.replace(",", "")) for s in (t, re.sub(r"(?<=[\d,]) (?=[\d,])", "", t)) for x in _NUM.findall(s)}
    vals = [abs(v) for r in rows for v in (r.get("was") or [r.get("prev")]) + (r.get("range") or [r.get("now")]) if v]
    signed = {(-1 if m[0] else 1) * float(m[1].replace(",", "")) for s in (t, re.sub(r"(?<=[\d,]) (?=[\d,])", "", t))
              for m in re.findall(r"((?:[△▲] ?|(?<![\d~])[-−])?)(\d[\d,]*(?:\.\d+)?)", s)}
    moves = [r["now"] - r["prev"] for r in rows if "増減" in flat and r.get("prev") is not None and r["now"] != r["prev"] and not (r.get("range") or r.get("was"))]
    return bool(vals) and any(u in flat and all(round(v / sc, 4) in toks for v in vals) and all(any(abs(d / sc - x) <= 1 for x in signed) for d in moves)
                              for sc, u in ((1e6, "百万円"), (1e3, "千円"), (1e8, "億円"), (1e4, "万円"), (1, "円")))


def pre_read(name, title, text, timeout=60):
    """적시공시(실적 속보·업적 예상 수정) -> {what, period, rows, fy, why, unsure}. 읽었는데 숫자가 없으면 {},
    **AI 가 답을 못 했으면 None**(부른 쪽이 나중에 다시 읽힌다). 읽은 숫자가 원문에 없으면 한 번 더 읽고, 그래도 없으면 unsure 를 단다."""
    if not enabled() or len(text or "") < 80:
        return {}
    p = None
    for _ in range(2):
        q = _pre_read(name, title, text, timeout)
        p = q if q or p is None else p
        if p and not p["unsure"]:
            break
    return p


def _side(v):
    """AI 가 적은 숫자 하나 또는 범위 [하한, 상한] -> (값 — 범위면 가운데, 범위면 [하한, 상한])."""
    xs = sorted(float(str(x).replace(",", "")) for x in (v if isinstance(v, list) else [v]) if x not in (None, ""))
    return (sum(xs) / len(xs) if xs else None), (xs if len(xs) == 2 and xs[0] < xs[1] else None)


def _pre_read(name, title, text, timeout):
    try:
        out = _ask(f"{PRE_ASK}회사: {name}\n제목: {title}\n\n{text[:12000]}", timeout)
        d = json.loads(re.search(r"\{.*\}", out, re.S).group(0)) if out else None
    except Exception as e:                                       # noqa: BLE001
        LOG("적시공시 읽기 실패:", name, repr(e)[:200])
        return None
    if d is None:
        return None
    rows = []
    for r in d.get("rows") or []:
        try:
            (now, to), (prev, was) = _side(r.get("now")), _side(r.get("prev"))
        except (TypeError, ValueError):
            continue
        if r.get("n") and now is not None:
            rows.append(dict({"n": str(r["n"])[:8], "now": now, "prev": prev}, **({"range": to} if to else {}), **({"was": was} if was else {})))
    if not rows:
        return {}
    why = [str(x).strip() for x in d.get("why") or [] if str(x).strip()]
    bad = [x for x in why if KANA.search(x) or HAN_ONLY.search(x)]
    if bad:
        fx = translate_lines(bad)
        why = [fx.get(x, x) for x in why if not KANA.search(fx.get(x, x))]
    return {"what": "가이던스 수정" if "가이던스" in str(d.get("what")) else "실적 미리보기",
            "period": str(d.get("period") or "")[:30], "rows": rows[:4],
            "fy": fy_guide(dict(d["fy"], eps=d["fy"].get("ni"))) if isinstance(d.get("fy"), dict) else None,      # 연간 표의 셋째 칸(eps)에 순이익
            "why": why[:3], "unsure": not nums_in(rows[:4], text)}


BIZ_ASK = ("아래 회사들이 **실제로 무엇을 만들거나 파는지** 회사마다 한국어 한 줄(25자 안팎)로 적어라. "
           "**가장 구체적인 제품 이름**까지 내려가서 쓴다 — '반도체 검사장비'가 아니라 '메모리 테스트 핸들러'·'HBM용 TC 본더'·"
           "'EUV 마스크 결함 검사기'처럼, '부품'이 아니라 '스마트폰 카메라 모듈용 액추에이터'처럼. 매출이 큰 대표 제품 한두 개. "
           "'~사업 영위', '종합 솔루션', '화학 공업', '장비 제조' 같은 교과서식·뭉뚱그린 표현은 금지. "
           "예: 에탄올 제조·판매 / 공장용 관류 보일러 / 메모리 테스트 핸들러 / 편의점 체인 운영 / 아이폰·맥. "
           "회사 이름을 되풀이하지 말 것. JSON 객체 {키: 한 줄} 로만 답한다.\n")


def biz_lines(items, timeout=120):
    """{키: '회사명 | 설명'} -> {키: '무엇을 파는지 한 줄'}. 실패하면 {}."""
    if not items or not enabled():
        return {}
    try:
        out = _ask(BIZ_ASK + json.dumps(items, ensure_ascii=False), timeout)
        m = re.search(r"\{.*\}", out, re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:                                       # noqa: BLE001
        LOG("비즈니스 한 줄 실패", repr(e)[:200])
        return {}
    if len(items) == 1 and len(d) == 1:          # 한 곳만 물었으면 키를 어떻게 적어 왔든 그 회사 것이다
        d = {next(iter(items)): next(iter(d.values()))}
    for k in list(d):                            # 'jp:3648' 대신 '3648' 로 적어 오는 일이 있다
        if k not in items:
            hit = [x for x in items if x.split(":")[-1] == k.split(":")[-1]]
            if hit:
                d[hit[0]] = d.pop(k)
    got = {k: str(v).strip().rstrip(".")[:40] for k, v in d.items()
           if k in items and v and not KANA.search(str(v)) and not HAN_ONLY.search(str(v))}
    if len(got) < len(items):
        LOG("비즈니스 한 줄 빠짐", len(items) - len(got), "곳", repr(out[:200]))
    return got


FY_ASK = ("아래는 일본 결산단신 첫 쪽(サマリー)의 글이다. '業績予想'(회사 예상) 표를 읽어라. "
          "① 통기(연간) 예상이 있으면 그것을: fy_end = 그 회계연도 끝 YYYY-MM. "
          "② 연간은 없고 '第3四半期(累計)'·'第2四半期(累計)' 같은 **누계 예상만** 있으면 그것을: cum_end = 그 누계 기간의 끝 YYYY-MM, cum_months = 누계 개월 수(3·6·9). "
          "금액 단위가 百万円이면 엔으로 환산(×1,000,000). 범위(〜)면 가운데 값. "
          'JSON 으로만: {"fy_end": "YYYY-MM" 또는 null, "cum_end": "YYYY-MM" 또는 null, "cum_months": 9, "rev": 매출(売上高·売上収益·営業収益), "op": 영업이익, "ni": 親会社株主に帰属する当期純利益} '
          "— 없는 항목은 null, 예상 자체가 없으면(未定·記載なし) {}.\n\n")

NQ_ASK = ("아래는 일본 회사의 결산 설명자료(IR)의 글이다. **다음 분기**(次四半期·来四半期·第N四半期 見通し·ガイダンス)의 "
          "회사 예상 매출(売上収益·売上高)과 영업이익(営業利益 — Non-GAAP 을 앞세우면 그것)을 읽어라. 분기 단독 값이어야 한다(누계·연간은 쓰지 않는다). "
          "금액은 엔 1단위로 환산(百万円 ×1,000,000 · 億円 ×100,000,000). 범위면 가운데 값. "
          'JSON 으로만: {"end": "그 분기가 끝나는 달 YYYY-MM", "rev": 숫자, "op": 숫자 또는 null} — 다음 분기 예상이 없으면 {}.\n\n')


def next_q_from_text(name, text, timeout=60):
    """IR 설명자료 글 -> {"end": "YYYY-MM", "rev", "op"} 또는 None (르네사스처럼 결산단신엔 없고 설명자료에만 다음 분기 전망)."""
    if not enabled() or len(text or "") < 300:
        return None
    m = re.search(r"(見通し|ガイダンス|予想|Outlook|Guidance)", text)
    win = text[max(0, (m.start() if m else 0) - 1500):(m.start() if m else 0) + 6000]
    try:
        d = first_json(_ask(f"{NQ_ASK}회사: {name}\n\n{win}", timeout))
    except Exception as e:                                       # noqa: BLE001
        LOG("다음 분기 예상 판독 실패:", name, repr(e)[:200])
        return None
    if not d or not re.match(r"\d{4}-\d{2}$", str(d.get("end") or "")):
        return None
    try:
        rev = float(str(d.get("rev")).replace(",", "")) if d.get("rev") not in (None, "") else None
        op = float(str(d.get("op")).replace(",", "")) if d.get("op") not in (None, "") else None
    except (TypeError, ValueError):
        return None
    if rev is None and op is None:
        return None
    return {"end": d["end"], "rev": rev, "op": op}


def first_json(out):
    """모델 답에서 첫 JSON 객체만 — 뒤에 말을 덧붙이면 탐욕 정규식이 깨졌다(일본오라쿠루 10/31)."""
    i = (out or "").find("{")
    if i < 0:
        return {}
    try:
        return json.JSONDecoder().raw_decode(out[i:])[0]
    except ValueError:
        return {}


def pdf_text(pdf_bytes, pages=2):
    """PDF 앞 몇 쪽 글 — poppler pdftotext 먼저(일본 결산단신의 CID 글꼴도 읽힌다), 안 되면 우리 판독기."""
    t = ""
    if shutil.which("pdftotext"):
        try:
            r = subprocess.run(["pdftotext", "-layout", "-l", str(pages), "-", "-"], input=pdf_bytes,
                               capture_output=True, timeout=30)
            t = r.stdout.decode("utf-8", "replace")
        except Exception as e:                                   # noqa: BLE001
            LOG("pdftotext 실패", repr(e)[:200])
    if len(t.strip()) < 200:
        import pdftext
        t = pdftext.extract_text(pdf_bytes, max_pages=pages) or ""
    return re.sub(r"[ \t]+", " ", t)


def fy_from_text(name, text, timeout=90):
    """결산단신 첫 쪽 글 -> {"fy_end", "rev", "op", "eps"(=순이익 자리)} 또는 None. XBRL 로 못 뽑았을 때 쓴다."""
    if not enabled() or len(text or "") < 200:
        return None
    try:
        out = _ask(f"{FY_ASK}회사: {name}\n\n{text[:6000]}", timeout)
        d = first_json(out)
    except Exception as e:                                       # noqa: BLE001
        LOG("연간 예상 판독 실패:", name, repr(e)[:200])
        return None
    if not d:
        LOG("연간 예상 판독 빈 답:", name, repr(out[:200]))
        return None
    if not d.get("fy_end") and re.match(r"\d{4}-\d{2}$", str(d.get("cum_end") or "")):
        g = fy_guide({"fy_end": d["cum_end"], "rev": d.get("rev"), "op": d.get("op"), "eps": d.get("ni")})
        if g:
            g["cum_end"] = g.pop("fy_end")
            try:
                g["cum_months"] = int(d.get("cum_months") or 9)
            except (TypeError, ValueError):
                g["cum_months"] = 9
        return g
    return fy_guide({"fy_end": d.get("fy_end"), "rev": d.get("rev"), "op": d.get("op"), "eps": d.get("ni")})


def why(name, text, timeout=85, names=None):
    """-> {"why": [...], "watch": [...], "guide": str} 또는 None."""
    text = (text or "").strip()
    if not enabled() or len(text) < 80:
        LOG("요약 건너뜀:", name, "원문", len(text))
        return None
    try:
        hint = ("\n\n이 회사 사업부 이름(우리 사이트 표기) — segs 의 n 은 같은 부문이면 **이 중 하나를 글자 그대로** 쓴다: "
                + json.dumps(names, ensure_ascii=False)) if names else ""
        out = _ask(f"회사: {name}{hint}\n\n자료 원문:\n{text[:LIMIT]}", timeout)
        m = re.search(r"\{.*\}", out, re.S)
        d = json.loads(m.group(0)) if m else {}
        if not d:
            LOG("요약 빈 응답:", name, repr(out[:300]))
    except Exception as e:                                       # noqa: BLE001
        LOG("요약 실패:", name, repr(e)[:300])
        return None
    clean = lambda xs: [str(x).strip() for x in (xs or []) if str(x).strip()]   # noqa: E731
    # 한국어만 — 일본어·한자가 남은 줄은 한 번 더 옮기게 한다(⚠️ 주의 줄에 일본어가 섞여 나갔다, 10/30).
    def ko(lines):
        bad = [x for x in lines if KANA.search(x) or HAN_ONLY.search(x)]
        if not bad:
            return lines
        fixed = translate_lines(bad)
        return [fixed.get(x, x) for x in lines if not (KANA.search(fixed.get(x, x)))]
    for k in ("why", "watch", "guide"):
        v = d.get(k)
        if isinstance(v, list):
            d[k] = ko([str(x) for x in v])
        elif isinstance(v, str) and v:
            d[k] = (ko([v]) or [""])[0]
    for k in ("key", "biz"):
        if isinstance(d.get(k), str) and (KANA.search(d[k]) or HAN_ONLY.search(d[k])):
            d[k] = (ko([d[k]]) or [""])[0]
    g = d.get("guide")
    res = {"why": clean(d.get("why"))[:3], "watch": clean(d.get("watch"))[:2],
           "guide": clean(g if isinstance(g, list) else [g] if g else [])[:2],
           "key": str(d.get("key") or "").strip()[:160], "biz": str(d.get("biz") or "").strip()[:60],
           "gstat": str(d.get("gstat") or "").strip()[:6]}
    g2 = fy_guide(d.get("fyg"))
    if g2:
        res["fyg"] = g2
    segs = []
    for x in d.get("segs") or []:
        try:
            v = float(str(x.get("v")).replace(",", "")) if x.get("v") is not None else None
            y = float(x["y"]) if x.get("y") not in (None, "") else None
            pv = float(str(x.get("p")).replace(",", "")) if x.get("p") not in (None, "") else None
        except (TypeError, ValueError, AttributeError):
            continue
        if x.get("n") and v is not None:
            segs.append({"n": str(x["n"])[:30], "v": v, "y": y, "p": pv})
    f = d.get("fin") if isinstance(d.get("fin"), dict) else None
    if f:
        def pair(v):
            try:
                a, b = v
                return [float(str(a).replace(",", "")) if a is not None else None,
                        float(str(b).replace(",", "")) if b is not None else None]
            except (TypeError, ValueError):
                return None
        fin = {k: pair(f.get(k)) for k in ("rev", "op", "ni")}
        if fin["rev"] and fin["rev"][0]:
            res["fin"] = dict(fin, period=str(f.get("period") or "")[:30], unit=str(f.get("unit") or "")[:20])
    segq = []
    for col in d.get("segq") or []:
        try:
            end = str(col.get("end") or "")[:7]
            vals = {str(k)[:30]: float(str(v).replace(",", "")) for k, v in (col.get("vals") or {}).items()
                    if v not in (None, "")}
        except (TypeError, ValueError, AttributeError):
            continue
        if re.match(r"\d{4}-\d{2}$", end) and len(vals) >= 2:
            segq.append({"end": end, "vals": vals})
    if segq:
        res["segq"] = segq[:16]
    if len(segs) >= 2:
        try:
            scale = float(d.get("scale") or 0)
        except (TypeError, ValueError):
            scale = 0
        res.update(segs=segs[:8], unit=str(d.get("unit") or "")[:20], basis=str(d.get("basis") or "")[:20])
    if segs or segq:
        try:
            scale = float(d.get("scale") or 0)
        except (TypeError, ValueError):
            scale = 0
        res["scale"] = scale if scale in (1, 1e3, 1e4, 1e6, 1e8, 1e9) else 0
    if not (res["why"] or res["watch"] or res["guide"] or res["key"]):
        LOG("요약 내용 없음:", name, "원문", len(text), repr(text[:120]))
        return None
    return res
