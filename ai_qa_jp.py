# -*- coding: utf-8 -*-
"""결산설명회 질의응답(`scrape_qa_jp.py` 가 찾은 자료)을 AI 로 **한글 정리 + 주제별 톤** 으로 만든다.

회원님(12/11) 승인한 예시(닌텐도) 그대로: 「핵심」 몇 줄 · 주제 칩 · 질문/답 · 분기별 톤 표(자신 있음 · 중립 · 자신 없음).
숫자·가이던스는 실적 탭에 이미 있으니 여기서는 **회사가 무엇을 어떤 말투로 답했나**만 담는다.

지키는 것
  - **자료에 없는 숫자를 싣지 않는다.** 답에 나온 숫자가 원문에 없으면 그 문답은 버린다(틀린 값 < 빈 값).
  - 한 번 물은 자료 묶음은 다시 묻지 않는다(`asked`). 한도에 걸리면 그 자리에서 멈춘다.
  - 지난 분기에 쓴 주제 이름을 넘겨 줘서 **같은 주제는 같은 이름**으로 잇게 한다 — 그래야 분기별 톤이 한 줄로 이어진다.
  - 저장소 밖(cwd=/tmp)에서 부른다 — CLAUDE.md 가 프롬프트에 붙지 않게.

쓰는 파일: `data/qa/jp_<코드>.json`(회사마다 — 상세창이 컨콜 탭을 열 때만 받는다) · `data/qa_ai_jp.json`(물어본 장부).

    python ai_qa_jp.py              # 아직 정리 안 된 최신 분기 전부(시간·횟수 예산 안에서)
    python ai_qa_jp.py 7974         # 한 곳만 — 넘긴 글 길이·답을 찍는다
    QA_BACK=4 python ai_qa_jp.py    # 지난 4분기까지 거슬러(백필)
"""
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

import ai_seg
from scrape_qa_jp import B2C, B2C_ONLY, doc_text, in_shard, period_q, qkey

HERE = Path(__file__).resolve().parent
SRC = HERE / "data" / "qa_jp.json"
DIR = HERE / "data" / "qa"
LEDGER = HERE / "data" / "qa_ai_jp.json"
VER = 9                       # 올리면 정리를 통째로 다시 한다
SECS = int(os.environ.get("QA_AI_SECS", "1500"))
MAX_CALLS = int(os.environ.get("QA_AI_MAX", "60"))
WORKERS = int(os.environ.get("QA_AI_WORKERS", "6"))
BACK = int(os.environ.get("QA_BACK", "5"))       # 회사마다 최신 몇 분기까지
MAX_CHARS = 36000
LV = {"g", "n", "w"}
FYM = {}

PROMPT = """아래는 일본 상장사 「{name}」({code})의 {q} 실적 결산설명회 자료다(일본어 또는 영어). 앞은 회사가 발표한 결산설명 자료(슬라이드 글, 없으면 비어 있다), 뒤는 질의응답 원문이다.
한국 증권사 애널리스트가 빠르게 읽을 한국어 정리를 JSON 하나로만 답하라. 다른 글은 쓰지 마라.

{{
 "core": [{{"h": "핵심을 8~16자 제목으로(명사형)", "s": "그 까닭·회사 태도 한 줄 40자 안팎", "c": "g|w|n"}}],
 "quotes": [{{"tag": "주목|필독|경고", "why": "왜 봐야 하나 20자 안팎", "who": "말한 사람 이름·직함(원문에 있을 때만)", "q": "경영진이 한 말을 한국어로 그대로 번역한 1~2문장(요약하지 않는다, 원문 언어로 두지 않는다). 가장 중요한 구절 하나를 ==구절== 로", "n": 0}}],
  "qa": [{{"t": "주제 2~8자", "q": "질문 요지 1~2문장(두 문장이면 \\n 으로 줄을 나눈다)", "a": [{{"who": "답한 사람 이름·직함(원문에 없으면 빈 글자)", "s": "이 사람이 한 말. 한 문장마다 \\n 으로 줄을 바꾼다. 가장 중요한 구절 하나를 ==구절== 로"}}]}}],
 "tone": [{{"theme": "주제 이름", "lv": "g|n|w", "say": "회사가 한 말을 20자 안팎으로"}}],
 "period": "원문에 적힌 결산 기간 표기를 원문 그대로(예: 2027年3月期 第2四半期 · FY2026 Q3). 없으면 빈 글자",
 "shift": "지난 분기들과 비교해 말투가 가장 크게 바뀐 점 한 문장(지난 분기 정보가 없으면 빈 글자)"
}}

규칙
- 원문에 있는 내용만. 추측·일반론·덧붙임 금지.
- 숫자는 원문에 적힌 그대로만 쓴다(단위 바꾸기·환산·반올림 금지). 원문에 없는 숫자는 절대 쓰지 않는다.
- qa 의 q·a 는 원문 말투 그대로 옮긴다: q 는 묻는 말("~인가?"), a 는 회사가 직접 말하는 "~다" 체. "~라고 답했다"·"~라고 했다" 같은 전하는 말투는 쓰지 않는다.
- a 는 말한 사람마다 한 덩어리({{"who","s"}})로 나눈다. 한 사람이 답하면 덩어리 하나. 이름을 문장 안에 (이름) 처럼 넣지 않는다.
- a 는 요지만 한두 문장으로 줄이지 말고, 회사가 든 까닭·숫자·조건을 살려 덩어리를 합쳐 3~8문장으로 쓴다. 한 문장(뜻 단위)마다 \\n 으로 줄을 바꾼다.
- 하이라이트(==구절==)는 덩어리마다 많아야 하나. 정말 중요한 구절만(숫자·전망이 바뀐 대목·처음 나온 말·경고). 문장 전체가 아니라 구절만.
- core 는 3~5개. 줄글로 길게 쓰지 않는다. h 는 한눈에 들어오는 짧은 제목(예: "신규 고객 유입 둔화"), s 는 그 까닭이나 회사 태도 한 줄. c: g=좋은 신호, w=주의·나쁜 신호, n=중립.
- quotes 는 이번 설명회에서 꼭 봐야 할 경영진 발언을 **진짜 중요한 것은 빠짐없이** 담는다(보통 3~5개, 많아야 5개 — 한눈에 봐야 하니 정말 중요한 것만 고르고, 진짜 중요한 게 적으면 적게): 처음 듣는 재밌는 말(주목), 투자 판단에 꼭 필요한 말(필독), 엄중하거나 경고 신호인 말(경고). 중요도가 낮은 말로 채우지 않는다. 중요한 것부터 적는다. 요약하지 말고 원문 발언을 그 말 그대로 **한국어로 번역**한다(일본어·영어 원문을 그대로 두지 않는다), "~다" 체. n 은 그 말이 나온 qa 의 번호(1부터, 발표 부분이면 0). core 와 같은 말을 되풀이하지 않는다.
- qa 는 중요한 것부터 최대 10개. 인사·절차 문답은 뺀다.
- core·quotes 는 질의응답만 보지 말고 **발표 자료까지 전체**에서 고른다. 질문이 안 나왔어도 회사가 발표에서 새로 내놓거나 힘준 이야기(새 사업·신제품·AI·주주환원·중기계획·전망 변경 등)는 빠뜨리지 않는다. 발표 자료에서 고른 quotes 는 n 을 0 으로 둔다.
- core 에는 실적·연간 예상 숫자를 다시 적지 않는다(실적 탭에 이미 있다). 회사가 무엇을 강조·걱정·바꿨는지, 질문이 어디에 몰렸는지를 쓴다.
- shift 에서 지난 분기를 "제공된 요약"·"앞선 자료" 처럼 부르지 말고 "지난 분기"·"3Q26" 처럼 쓴다.
- tone 은 투자 판단에 중요한 주제 3~6개. lv: g=자신 있음(낙관·확신), n=중립, w=자신 없음(신중·우려·불확실).
- 주제 이름은 짧게. 아래 지난 분기 주제와 같은 이야기면 **반드시 그 이름을 그대로** 쓴다.
- 일본어 낱말을 그대로 두지 말고 한국어로 옮긴다(通期→연간, 据え置き→유지, 痛み→부담, 億円→억 엔, 7-9月→7~9월, 2028年→2028년). 제품·회사·사람 이름만 원문 표기를 살린다.
- 원문에 결산설명회 말고 다른 설명회(사업설명회·IR Day 등)가 섞여 있으면 결산설명회를 중심으로 정리한다.
- 원문이 질의응답이 아니면 {{"none": true}} 만 답한다.

지난 분기 주제와 톤:
{prior}

결산설명 자료(발표):
{pres}

질의응답 원문:
{text}
"""

# 질의응답 자료를 못 찾은 회사 — TDnet 결산설명 자료(슬라이드)만으로 정리한다(12/12 회원님 "일본 회사 컨콜이나
# 실적발표 자료로 마저 채워 — AI·소비재 위주로 전부"). 질문이 없으니 qa 는 비워도 되고, 핵심·발언·톤만 받는다.
PROMPT_P = PROMPT.replace("뒤는 질의응답 원문이다.", "질의응답 원문은 없다(회사가 공개하지 않았다).").replace(
    "- qa 는 중요한 것부터 최대 10개. 인사·절차 문답은 뺀다.",
    "- 질의응답 원문이 없으니 qa 는 빈 목록 [] 으로 둔다. 문답을 지어내지 않는다. quotes 는 자료에 적힌 회사 문장을 옮기고 n 은 0, who 는 빈 글자.").replace(
    "- 원문이 질의응답이 아니면 {{\"none\": true}} 만 답한다.",
    "- 자료가 결산설명 자료가 아니면 {{\"none\": true}} 만 답한다.")
PRES_SECT = {"電気機器", "精密機器", "情報通信", "通信", "小売業", "食品", "繊維", "その他製造", "サービス"}   # AI·전자·인터넷 + 소비재
PRES_DAYS = int(os.environ.get("QA_PRES_DAYS", "430"))   # 4분기 + 여유

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _norm(s):
    return unicodedata.normalize("NFKC", s or "").replace(",", "")


def nums_ok(s, src_norm):
    """답에 나온 숫자가 원문에 다 있나. 한 자리 숫자(1분기·3개 같은)는 보지 않는다.
    src_norm 이 None 이면 대조하지 않는다 — 에이전트가 원문을 직접 읽은 정리(ai_qa_agent_jp.py, 회원님 12/13 승인)."""
    if src_norm is None:
        return True
    s = re.sub(r"\d[QH]\d{2}|FY\d+|20\d{2}\s*년", " ", _norm(s))
    for m in NUM.finditer(s):
        n = m.group(0).rstrip(".")
        if len(n.replace(".", "")) < 2:
            continue
        if n not in src_norm:
            return False
    return True


def looks_qa(t):
    return len(t) >= 400 and bool(re.search(r"質問|質疑|回答|Ｑ|Q[\s.:：0-9]|Question|Answer", t))


def parse(ans):
    m = re.search(r"\{.*\}", ans or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def clean(j, src_norm, need_qa=True):
    """AI 답을 거른다 — 모양이 틀리거나 원문에 없는 숫자가 든 줄은 버린다."""
    if not isinstance(j, dict) or j.get("none"):
        return None, "질의응답 아님"
    s = lambda x, n: re.sub(r"\s+", " ", str(x or "").replace("\ufffd", "")).strip()[:n]   # 깨진 글자(�) 빼기

    def lines(x, n):
        """줄바꿈(문장마다)은 살리고, ==하이라이트== 는 짝이 맞을 때만 둔다(12/12 — 닌텐도 예시 모양)."""
        ls = (re.sub(r"[ \t\u3000]+", " ", y).strip() for y in str(x or "").replace("\ufffd", "").replace("\\n", "\n").split("\n"))
        t = "\n".join(l for l in ls if l)[:n]
        return t if t.count("==") % 2 == 0 else t.replace("==", "")
    def hl1(t):
        """하이라이트는 덩어리마다 하나 — 둘째부터는 표시만 뗀다(12/12 회원님 "진짜 중요한 것만")."""
        parts = t.split("==")
        if len(parts) < 5:
            return t
        return "==".join(parts[:3]) + "".join(parts[3:])
    core = []
    for x in (j.get("core") or [])[:6]:
        if isinstance(x, dict):
            h, d, c = s(x.get("h"), 30), s(x.get("s"), 90), x.get("c") if x.get("c") in LV else "n"
        else:
            h, d, c = "", s(x, 120), "n"
        if (h or d) and nums_ok(h + " " + d, src_norm):
            core.append({"h": h, "s": d, "c": c})
    core = core[:5]
    qa, dropped = [], 0
    for x in (j.get("qa") or [])[:12]:
        if not isinstance(x, dict):
            continue
        q, t = lines(x.get("q"), 300), s(x.get("t"), 16)
        raw = x.get("a")
        if isinstance(raw, str):                                # 옛 모양(글 하나)도 받는다
            raw = [{"who": x.get("who") or "", "s": raw}]
        segs = []
        for g in (raw or [])[:4] if isinstance(raw, list) else []:
            if isinstance(g, dict) and lines(g.get("s"), 1000):
                segs.append({"who": s(g.get("who"), 60), "s": hl1(lines(g.get("s"), 1000))})
        if not (q and segs):
            continue
        if not (nums_ok(q, src_norm) and all(nums_ok(g["s"], src_norm) for g in segs)):
            dropped += 1
            continue
        qa.append({"t": t or "기타", "q": q.replace("==", ""), "a": [g if g["who"] else {"s": g["s"]} for g in segs]})
    quotes = []
    for x in (j.get("quotes") or [])[:10]:
        if not isinstance(x, dict):
            continue
        qt = hl1(lines(x.get("q"), 300))
        # 한국어로 옮기지 않고 원문(일본어·영어)대로 둔 인용은 버린다 — 12/12 첫 판에 일본어 그대로 나왔다
        if not qt or not nums_ok(qt, src_norm) or len(re.findall(r"[가-힣]", qt)) < len(qt) * .3:
            continue
        r = {"tag": x.get("tag") if x.get("tag") in ("주목", "필독", "경고") else "주목", "why": s(x.get("why"), 40), "q": qt}
        if s(x.get("who"), 60):
            r["who"] = s(x.get("who"), 60)
        try:
            n = int(x.get("n") or 0)
            if 1 <= n <= len(qa):
                r["n"] = n
        except (TypeError, ValueError):
            pass
        quotes.append(r)
    quotes = quotes[:5]
    tone = []
    for x in (j.get("tone") or [])[:6]:
        if not isinstance(x, dict) or x.get("lv") not in LV:
            continue
        th, say = s(x.get("theme"), 16), s(x.get("say"), 60)
        if th and say and nums_ok(say, src_norm):
            tone.append({"theme": th, "lv": x["lv"], "say": say})
    shift = s(j.get("shift"), 200)
    if shift and not nums_ok(shift, src_norm):
        shift = ""
    if not need_qa:
        if len(core) < 2 or not (quotes or tone):
            return None, f"발표자료 정리가 빈약하다(핵심 {len(core)} · 발언 {len(quotes)})"
    elif len(qa) < 2:
        return None, f"문답이 너무 적다({len(qa)} · 숫자 탈락 {dropped})"
    return {"core": core, "quotes": quotes, "qa": qa, "tone": tone, "shift": shift, "dropped": dropped,
            "period": s(j.get("period"), 40)}, ""


def prior_text(events, q):
    lines = []
    for ev in sorted(events, key=lambda e: qkey(e["q"]), reverse=True):
        if qkey(ev["q"]) >= qkey(q):       # 글자 비교("4Q25" >= "1Q26")는 연도를 못 본다 — 미래 분기가 '지난 분기'로 들어갔었다(12/12)
            continue
        for t in ev.get("tone") or []:
            lines.append(f"- {ev['q']} · {t['theme']} · {t['lv']} · {t['say']}")
    return "\n".join(lines[:24]) or "(없음)"


PRES_CHARS = 16000
PRES_RE = re.compile(r"決算説明|説明会資料|説明資料|プレゼンテーション|Presentation|補足資料|補足説明|決算補足", re.I)
_TD = {}


def pres_text(code, q, day=""):
    """그 분기 TDnet 결산설명 자료(슬라이드·보충자료) 글 — 질의응답에 안 나온 발표 내용도 핵심에 넣으려고(12/12 회원님
    "코스트코는 뷰티·AI 얘기도 했는데 Q&A 에 없다고 빠졌다"). 제목의 결산기(2027年3月期 第2四半期)로 분기를 맞춘다 —
    질의응답 자료는 날짜가 비어 있는 일이 많다(ZOZO·協和キリン). TDnet 에 안 올리는 회사(信越 등)는 ''."""
    import scrape_qa_jp as S
    try:
        if code not in _TD:
            raw = S.mi.get_bytes(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300", timeout=30)
            _TD[code] = (json.loads(raw.decode("utf-8", "replace")) if raw else {}).get("items") or []
    except Exception:                                       # noqa: BLE001
        _TD[code] = []
    try:
        d0 = date.fromisoformat(day[:10]) if day else None
    except ValueError:
        d0 = None
    best = None
    for it in _TD[code]:
        it = it.get("Tdnet", it)
        du, ti, pd_ = it.get("document_url") or "", it.get("title") or "", (it.get("pubdate") or "")[:10]
        if not du.lower().endswith(".pdf") or not PRES_RE.search(ti) or re.search(r"質疑|Q\s*&\s*A|動画|書き起こし|訂正", ti):
            continue
        rank = 0 if re.search(r"説明|プレゼン|Presentation", ti, re.I) else 1      # 슬라이드가 숫자표(補足)보다 먼저
        if period_q(ti, FYM.get(code, 3)) == q:
            k = (0, rank)
        elif d0:
            try:
                gap = (d0 - date.fromisoformat(pd_)).days
            except ValueError:
                continue
            if not -3 <= gap <= 45:
                continue
            k = (1, rank, abs(gap))
        else:
            continue
        if best is None or k < best[0]:
            best = (k, du.rsplit("/", 1)[-1])
    if not best:
        return ""
    try:
        t = doc_text({"url": f"https://www2.jpx.co.jp/disc/{code}0/{best[1]}", "kind": "pdf"}, pages=50)
    except Exception:                                       # noqa: BLE001
        return ""
    t = re.sub(r"[ \t\u3000]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()[:PRES_CHARS]



def latest_pres(code):
    """그 회사의 최근 TDnet 결산설명 자료들 → [(분기, 파일, 제목, 날짜)] 최신 BACK 분기(12/12 회원님 "회사당 4분기 —
    톤 변화를 보게"). 제목에서 분기를 못 읽은 자료는 버린다(분기를 지어 붙이지 않는다)."""
    import scrape_qa_jp as S
    try:
        if code not in _TD:
            raw = S.mi.get_bytes(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{code}.json?limit=300", timeout=30)
            _TD[code] = (json.loads(raw.decode("utf-8", "replace")) if raw else {}).get("items") or []
    except Exception:                                       # noqa: BLE001
        _TD[code] = []
    best = {}
    for it in _TD[code]:
        it = it.get("Tdnet", it)
        du, ti, pd_ = it.get("document_url") or "", it.get("title") or "", (it.get("pubdate") or "")[:10]
        if not du.lower().endswith(".pdf") or not re.search(r"決算説明|説明会資料|説明資料|プレゼンテーション|Presentation", ti, re.I) \
                or re.search(r"質疑|Q\s*&\s*A|動画|書き起こし|訂正|英文|English", ti, re.I):
            continue
        try:
            if (date.today() - date.fromisoformat(pd_)).days > PRES_DAYS:
                continue
        except ValueError:
            continue
        q = period_q(ti, FYM.get(code, 3))
        if q and (q not in best or pd_ > best[q][3]):
            best[q] = (q, du.rsplit("/", 1)[-1], ti, pd_)
    # 분기마다 가장 새 자료 하나, 최신 BACK 분기 — 오래된 분기부터(앞 분기 주제 이름을 다음 분기가 이어 쓰게)
    return sorted(sorted(best.values(), key=lambda x: qkey(x[0]), reverse=True)[:BACK], key=lambda x: qkey(x[0]))

def _cap(code, _c={}):
    """시총(달러 bn) — 정리 차례용. 모르면 0."""
    if not _c:
        try:
            d = json.loads((Path(__file__).resolve().parent / "data" / "caps.json").read_text(encoding="utf-8"))
            _c.update(d.get("caps", d))
        except (OSError, ValueError):
            _c["_"] = 0
    v = _c.get("jp:" + code)
    v = v if isinstance(v, (int, float)) else 0
    from scrape_qa_jp import PRIORITY                    # 소비재·게임·시계·인터넷·AI 핵심 회사는 시총이 작아도 앞으로
    return v + (1e9 if code in PRIORITY else 0)

def main():
    only = [a for a in sys.argv[1:] if re.fullmatch(r"[0-9A-Z]{4}", a)]
    if ai_seg.ENGINE == "codex":
        if not shutil.which("codex"):
            print("codex CLI 가 없다 — 아무것도 안 한다.")
            return
    elif not shutil.which("claude") or not (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("CLAUDE_CODE_REMOTE")):
        print("claude CLI 나 CLAUDE_CODE_OAUTH_TOKEN 이 없다 — 아무것도 안 한다.")
        return
    src = json.loads(SRC.read_text(encoding="utf-8"))
    try:
        led = json.loads(LEDGER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        led = {}
    if led.get("v") != VER:
        led = {"v": VER, "asked": {}, "fail": {}}
    DIR.mkdir(exist_ok=True)
    names = {}
    try:
        for r in json.loads((HERE / "data" / "earnings.json").read_text(encoding="utf-8"))["rows"]:
            names[r["code"]] = r["name"]
            m = re.match(r"(\d{1,2})月", r.get("fy") or "")
            if m:
                FYM[r["code"]] = int(m.group(1))
    except (OSError, ValueError, KeyError):
        pass
    todo, irp = [], {}
    for code, docs in (src.get("docs") or {}).items():
        if (only and code not in only) or not in_shard(code) or (B2C_ONLY and code not in B2C):
            continue
        by_q = {}
        for d in docs:
            by_q.setdefault(d["q"], []).append(d)
        # 회사 IR 에서 주운 결산설명 슬라이드(pres)는 질의응답이 아니다 — 질의응답이 있는 분기에 곁들이기만 한다
        qs = [q for q in by_q if any(not d.get("pres") for d in by_q[q])]
        for q in sorted(qs, key=qkey, reverse=True)[:BACK]:
            ds = sorted((d for d in by_q[q] if not d.get("pres")), key=lambda d: d["url"])
            irp[(code, q)] = [d for d in by_q[q] if d.get("pres")]
            key = code + "|" + q + "|" + hashlib.sha1(" ".join(d["url"] for d in ds).encode()).hexdigest()[:10]
            if key in led["asked"] and not only:
                continue
            if (led["fail"].get(key) or 0) >= 3 and not only:
                continue
            todo.append((-qkey(q), code, q, ds, key))
    # 회사 하나는 한 일꾼이 오래된 분기부터 — 앞 분기 주제 이름을 다음 분기가 이어 쓴다(톤 표의 줄이 이어지게).
    # 회사끼리는 최신 분기가 새로운 회사부터.
    jobs = {}
    for it in todo:
        jobs.setdefault(it[1], []).append(it)
    jobs = sorted((sorted(v, reverse=True) for v in jobs.values()), key=lambda v: (v[-1][0], -_cap(v[-1][1]), v[-1][1]))   # 같은 분기면 시총 큰 회사부터(12/12 — 전체로 넓혀서)
    print(f"질의응답 정리 대상 {len(todo)}건 · {len(jobs)}곳")
    # 질의응답 자료가 없는 AI·소비재 회사 — 결산설명 자료만으로(12/12). 우선 회사·시총 큰 순.
    pres_jobs = []
    if os.environ.get("QA_PRES", "1") != "0" and not only:
        import markets
        from scrape_qa_jp import PRIORITY
        # 질의응답 자료가 있어도 글을 못 꺼냈거나(JT 영상 페이지) IR 슬라이드만 있는 회사(아지노모토·혼다)는 설명자료로 —
        # 12/12 B2C 42곳이 '자료는 있는데 정리 안 됨'으로 빠졌다. 이번에 질의응답을 정리할 회사만 뺀다.
        qa_codes = {it[1] for it in todo} if B2C_ONLY else ({it[1] for it in todo} | set((src.get("docs") or {}).keys()))
        sects = {}
        try:
            for r in json.loads((HERE / "data" / "earnings.json").read_text(encoding="utf-8"))["rows"]:
                sects[r["code"]] = r.get("sector") or ""
        except (OSError, ValueError, KeyError):
            pass
        chk = led.setdefault("pchk", {})
        today = date.today().isoformat()
        if B2C_ONLY:
            for c in B2C:
                sects.setdefault(c, "")
        for c, sec in sects.items():
            if c in qa_codes or not in_shard(c) or not ((c in B2C) if B2C_ONLY else (sec in PRES_SECT or c in PRIORITY)):
                continue
            if markets.excluded("jp", names.get(c, ""), sec, key="jp:" + c):
                continue
            last = chk.get(c) or ""
            try:
                if last and not B2C_ONLY and (date.today() - date.fromisoformat(last)).days < 5:   # B2C 만 돌 땐 매번(183곳뿐)   # 새 자료 없으면 5일에 한 번만 다시 본다
                    continue
            except ValueError:
                pass
            pres_jobs.append(c)
        pres_jobs.sort(key=lambda c: (-_cap(c), c))
        print(f"발표자료로 정리할 후보 {len(pres_jobs)}곳(AI·소비재, 질의응답 자료 없음)")
    if todo or pres_jobs:
        # 엔진을 일꾼 셋이 동시에 바꾸면 한 번 실패에 엔진 셋이 다 '써 봤다'로 찍혀 멈춘다(12/11 떠보기). 먼저 혼자 한 번 묻는다.
        try:
            ai_seg.claude("OK 라고만 답하라.")
        except ai_seg.Limited as e:
            print(f"  ! 쓸 수 있는 AI 가 없다 — 멈춘다: {e}"[:300])
            todo, jobs, pres_jobs = [], [], []
        except Exception as e:                              # noqa: BLE001
            print(f"  ! 시험 질문 실패 {e!r}"[:200])
    lock = threading.Lock()
    cnt = {"calls": 0, "ok": 0, "stop": False}
    t0 = time.time()

    def one(item):
        _k, code, q, ds, key = item
        with lock:
            if cnt["stop"] or (not only and (time.time() - t0 > SECS or cnt["calls"] >= MAX_CALLS)):
                return
        texts = []
        for d in sorted(ds, key=lambda d: -d.get("earn", 0)):          # 결산설명회 자료가 앞에 — 글 상한에 잘리지 않게
            t = doc_text(d)
            if looks_qa(t):
                texts.append(t)
        if not texts:
            with lock:
                led["fail"][key] = (led["fail"].get(key) or 0) + 1
            print(f"  {code} {q}: 글을 못 꺼냄({len(ds)}건)")
            return
        text = "\n\n----\n\n".join(texts)[:MAX_CHARS]
        path = DIR / f"jp_{code}.json"
        with lock:
            try:
                cur = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cur = {"code": code, "events": []}
            cnt["calls"] += 1
        pres = pres_text(code, q, max(d.get("date") or "" for d in ds))
        for d in ([] if pres else irp.get((code, q)) or []):          # TDnet 에 없으면 회사 홈페이지 슬라이드
            try:
                t = re.sub(r"[ \t\u3000]+", " ", doc_text(d))
            except Exception:                               # noqa: BLE001
                continue
            pres = re.sub(r"\n\s*\n+", "\n", t).strip()[:PRES_CHARS]
            if len(pres) > 500:
                break
        prompt = PROMPT.format(name=names.get(code, code), code=code, q=q, prior=prior_text(cur["events"], q), pres=pres or "(없음)", text=text)
        try:
            ans = ai_seg.claude(prompt)
        except ai_seg.Limited as e:
            print(f"  ! 한도·과부하 — 여기서 멈춘다: {e}"[:300])
            with lock:
                cnt["stop"] = True
                led["limited"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            return
        except Exception as e:                              # noqa: BLE001
            print(f"  ! {code} {q} {e!r}"[:200])
            with lock:
                led["fail"][key] = (led["fail"].get(key) or 0) + 1
            return
        got, why = clean(parse(ans), _norm(pres + "\n" + text))
        if only:
            print(f"  [{code} {q}] 원문 {len(text):,}자 · 답 {len(ans):,}자")
            print(ans[:3000])
        with lock:
            led["asked"][key] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            if not got:
                print(f"  {code} {q}: 탈락 — {why}")
                return
            try:
                cur = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cur = {"code": code, "events": []}
            pq = period_q(got.get("period", ""), FYM.get(code, 3))
            # 찾을 때 정한 분기는 '○年3月期' 같은 연도 표기만으로 뒤집지 않는다 — 원문 머리말의 지난해 표기를 읽어
            # 2Q26·3Q26 설명회가 둘 다 1Q26 으로 덮인 적이 있다(12/12 4732). 분기 표기(第N四半期·Q2)가 있을 때만 바꾼다.
            if pq and not re.search(r"四半期|Q\s*\d|\dQ|[上下]期|半期|中間", got.get("period", ""), re.I):
                pq = ""
            if pq and pq != q:
                print(f"  ! {code} 분기 다름: 찾을 때 {q} · 원문 표기 {got['period']} → {pq} 로 싣는다")
            ev = {"q": pq or q, "date": max(d.get("date") or "" for d in ds), "src": [d["url"] for d in ds],
                  "title": ds[0].get("label", "")[:80], **{k: v for k, v in got.items() if k not in ("dropped", "period")}}
            # 같은 자료로 만든 다른 분기 칸은 지운다 — 분기를 잘못 붙였던 것을 다시 정리할 때 옛 칸이 남지 않게
            cur["events"] = sorted([e for e in cur["events"] if e["q"] != ev["q"] and sorted(e.get("src") or []) != sorted(ev["src"])] + [ev], key=lambda e: qkey(e["q"]), reverse=True)
            cur["name"] = names.get(code, cur.get("name", ""))
            cur["v"] = VER
            path.write_text(json.dumps(cur, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            cnt["ok"] += 1
        print(f"  ✓ {code} {q} 발표 {len(pres):,}자 · 문답 {len(got['qa'])} · 톤 {len(got['tone'])} · 숫자 탈락 {got['dropped']}")

    def one_pres(code):
        with lock:
            if cnt["stop"] or time.time() - t0 > SECS or cnt["calls"] >= MAX_CALLS:
                return
        by = {x[0]: (x[0], f"https://www2.jpx.co.jp/disc/{code}0/{x[1]}", x[2], x[3]) for x in latest_pres(code)}
        for d in sorted((src.get("docs") or {}).get(code) or [], key=lambda d: 0 if re.search(r"script|原稿|説明", d.get("label", "") + d["url"], re.I) else 1):
            if d.get("pres") and d.get("q") and d["q"] not in by:
                by[d["q"]] = (d["q"], d["url"], d.get("label", ""), d.get("date") or "")
        for got_p in sorted(sorted(by.values(), key=lambda x: qkey(x[0]), reverse=True)[:BACK], key=lambda x: qkey(x[0])):
            one_pres_q(code, *got_p)
        with lock:                                          # 시간·횟수에 걸려 덜 했으면 다음 실행이 이어서
            if not (cnt["stop"] or time.time() - t0 > SECS or cnt["calls"] >= MAX_CALLS):
                led["pchk"][code] = date.today().isoformat()

    def one_pres_q(code, q, url, title, pd_):
        with lock:
            if cnt["stop"] or time.time() - t0 > SECS or cnt["calls"] >= MAX_CALLS:
                return
        key = f"{code}|P|{url.rsplit('/', 1)[-1][:60]}"
        path = DIR / f"jp_{code}.json"
        try:
            cur = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = {"code": code, "events": []}
        if key in led["asked"] or (led["fail"].get(key) or 0) >= 2 or any(e["q"] == q for e in cur["events"]):
            return
        try:
            t = doc_text({"url": url, "kind": "pdf" if url.lower().split("?")[0].endswith(".pdf") else "html"}, pages=50)
        except Exception:                                   # noqa: BLE001
            t = ""
        t = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\u3000]+", " ", t or "")).strip()[:PRES_CHARS]
        if len(t) < 800:                                    # 그림뿐인 슬라이드 — 글이 없으면 묻지 않는다
            with lock:
                led["fail"][key] = (led["fail"].get(key) or 0) + 1
            return
        with lock:
            if cnt["calls"] >= MAX_CALLS:
                return
            cnt["calls"] += 1
        prompt = PROMPT_P.format(name=names.get(code, code), code=code, q=q, prior=prior_text(cur["events"], q), pres=t, text="(없음)")
        try:
            ans = ai_seg.claude(prompt)
        except ai_seg.Limited as e:
            print(f"  ! 한도·과부하 — 여기서 멈춘다: {e}"[:300])
            with lock:
                cnt["stop"] = True
                led["limited"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            return
        except Exception as e:                              # noqa: BLE001
            print(f"  ! {code} {q} {e!r}"[:200])
            with lock:
                led["fail"][key] = (led["fail"].get(key) or 0) + 1
            return
        got, why = clean(parse(ans), _norm(t), need_qa=False)
        with lock:
            led["asked"][key] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            if not got:
                print(f"  {code} {q}: 탈락(발표자료) — {why}")
                return
            try:
                cur = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cur = {"code": code, "events": []}
            ev = {"q": q, "date": pd_, "src": [url], "title": title[:80], "srcnote": "결산 설명자료로 정리(질의응답 없음)",
                  **{k: v for k, v in got.items() if k not in ("dropped", "period")}}
            cur["events"] = sorted([e for e in cur["events"] if e["q"] != q] + [ev], key=lambda e: qkey(e["q"]), reverse=True)
            cur["name"] = names.get(code, cur.get("name", ""))
            cur["v"] = VER
            path.write_text(json.dumps(cur, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            cnt["ok"] += 1
        print(f"  ✓ {code} {q} 발표자료만 {len(t):,}자 · 핵심 {len(got['core'])} · 발언 {len(got['quotes'])} · 톤 {len(got['tone'])}")

    def company(items):
        for it in items:
            one(it)

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(company, jobs))
        list(ex.map(one_pres, pres_jobs))
    left = [c for c in pres_jobs if led.get("pchk", {}).get(c) != date.today().isoformat()]
    more = not cnt["stop"] and (cnt["calls"] >= MAX_CALLS or time.time() - t0 > SECS or bool(left and cnt["calls"]))
    try:
        Path(os.environ.get("GITHUB_OUTPUT", "/dev/null")).open("a").write(f"more={1 if more else 0}\n")
    except OSError:
        pass
    led["ts"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    LEDGER.write_text(json.dumps(led, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    u = ai_seg.USED
    print(f"질의응답 정리: 물어본 {cnt['calls']} · 실은 {cnt['ok']} · 토큰 입력 {u['in']:,} 출력 {u['out']:,}")


if __name__ == "__main__":
    main()
