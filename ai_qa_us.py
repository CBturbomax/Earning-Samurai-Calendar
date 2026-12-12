# -*- coding: utf-8 -*-
"""미국 회사 실적 컨퍼런스콜 원문(`scrape_qa_us.py` 가 찾은 모틀리풀 주소)을 AI 로 **한글 정리 + 주제별 톤** 으로 만든다.

회원님(12/12): "미국 회사들은 지피티 6.3 으로 쓰면 안되나?" — 그래서 이 정리는 **코덱스(GPT)로만** 돈다.
워크플로가 `AI_ENGINE=codex`·`CODEX_MODEL=gpt-6.3-astra` 를 주고 Claude 토큰(TOK1·TOK2)은 넘기지 않는다
→ 코덱스가 막히면 Claude 로 넘어가지 않고 그 자리에서 멈춘다(Claude 한도를 미국 정리에 쓰지 않는다).

모양·거르기는 일본(`ai_qa_jp.py`)과 같다 — 「핵심」 · 주제 칩 · 질문/답 · 분기별 톤 표. 같은 화면(컨콜 탭)에 그대로 뜬다.
다른 점
  - 원문이 영어 대본(사회자·경영진 발표·질의응답)이다. 경영진 발표도 통째로 넘긴다(12/12 — 질문에 안 나온 발표 내용도 핵심에 넣는다).
  - 숫자는 원문 그대로(달러·billion 표기 그대로) — 원문에 없는 숫자가 든 줄은 버린다(`nums_ok`).

쓰는 파일: `data/qa/us_<티커>.json`(같은 회사 다른 티커 GOOGL 등에도 같은 내용) · `data/qa_ai_us.json`(물어본 장부).

    python ai_qa_us.py              # 아직 정리 안 된 최신 분기 전부(시간·횟수 예산 안에서)
    python ai_qa_us.py NVDA         # 한 곳만 — 넘긴 글 길이·답을 찍는다
    QA_BACK=4 python ai_qa_us.py    # 지난 4분기까지 거슬러(백필)
"""
import html
import json
import os
import re
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

import ai_seg
from ai_qa_jp import _norm, clean, parse, prior_text
from scrape_qa_jp import qkey
from scrape_qa_us import get

HERE = Path(__file__).resolve().parent
SRC = HERE / "data" / "qa_us.json"
DIR = HERE / "data" / "qa"
LEDGER = HERE / "data" / "qa_ai_us.json"
VER = 6                       # 올리면 정리를 통째로 다시 한다(옛 칸도 비운다 — 분기 이름이 바뀌었을 수 있다)
SECS = int(os.environ.get("QA_AI_SECS", "1500"))
MAX_CALLS = int(os.environ.get("QA_AI_MAX", "60"))
WORKERS = int(os.environ.get("QA_AI_WORKERS", "6"))
BACK = int(os.environ.get("QA_BACK", "5"))
PREP_CHARS = 30000                # 경영진 발표도 통째로 — 질문에 안 나온 발표 내용(새 사업·AI 등)도 핵심에 넣는다(12/12 회원님)
QA_CHARS = 30000                  # 질의응답은 넉넉히

PROMPT = """아래는 미국 상장사 「{name}」({code})의 {fq}(달력 기준 {q}) 실적 컨퍼런스콜 대본이다(영어).
앞부분은 경영진 발표, 뒷부분은 애널리스트 질의응답이다.
한국 증권사 애널리스트가 빠르게 읽을 한국어 정리를 JSON 하나로만 답하라. 다른 글은 쓰지 마라.

{{
 "core": [{{"h": "핵심을 8~16자 제목으로(명사형)", "s": "그 까닭·회사 태도 한 줄 40자 안팎", "c": "g|w|n"}}],
 "quotes": [{{"tag": "주목|필독|경고", "why": "왜 봐야 하나 20자 안팎", "who": "말한 사람 이름·직함(원문에 있을 때만)", "q": "경영진이 한 말을 한국어로 그대로 번역한 1~2문장(요약하지 않는다, 원문 언어로 두지 않는다). 가장 중요한 구절 하나를 ==구절== 로", "n": 0}}],
  "qa": [{{"t": "주제 2~8자", "q": "질문 요지 1~2문장(두 문장이면 \\n 으로 줄을 나눈다)", "a": [{{"who": "답한 사람 이름·직함(원문에 없으면 빈 글자)", "s": "이 사람이 한 말. 한 문장마다 \\n 으로 줄을 바꾼다. 가장 중요한 구절 하나를 ==구절== 로"}}]}}],
 "tone": [{{"theme": "주제 이름", "lv": "g|n|w", "say": "회사가 한 말을 20자 안팎으로"}}],
 "period": "",
 "shift": "지난 분기들과 비교해 말투가 가장 크게 바뀐 점 한 문장(지난 분기 정보가 없으면 빈 글자)"
}}

규칙
- 원문에 있는 내용만. 추측·일반론·덧붙임 금지.
- 숫자는 원문에 적힌 숫자 그대로만 쓴다. 환산·반올림 금지($2.5 billion → 25억 달러처럼 바꾸지 말고 "$2.5 billion" 또는 "2.5 billion 달러"). 원문에 없는 숫자는 절대 쓰지 않는다.
- qa 의 q·a 는 원문 말투 그대로 옮긴다: q 는 묻는 말("~인가?"), a 는 회사가 직접 말하는 "~다" 체. "~라고 답했다"·"~라고 했다" 같은 전하는 말투는 쓰지 않는다.
- a 는 말한 사람마다 한 덩어리({{"who","s"}})로 나눈다. 한 사람이 답하면 덩어리 하나. 이름을 문장 안에 (이름) 처럼 넣지 않는다.
- a 는 요지만 한두 문장으로 줄이지 말고, 회사가 든 까닭·숫자·조건을 살려 덩어리를 합쳐 3~8문장으로 쓴다. 한 문장(뜻 단위)마다 \\n 으로 줄을 바꾼다.
- 하이라이트(==구절==)는 덩어리마다 많아야 하나. 정말 중요한 구절만(숫자·전망이 바뀐 대목·처음 나온 말·경고). 문장 전체가 아니라 구절만.
- core 는 3~5개. 줄글로 길게 쓰지 않는다. h 는 한눈에 들어오는 짧은 제목(예: "신규 고객 유입 둔화"), s 는 그 까닭이나 회사 태도 한 줄. c: g=좋은 신호, w=주의·나쁜 신호, n=중립.
- quotes 는 이번 설명회에서 꼭 봐야 할 경영진 발언을 **진짜 중요한 것은 빠짐없이** 담는다(보통 3~5개, 많아야 5개 — 한눈에 봐야 하니 정말 중요한 것만 고르고, 진짜 중요한 게 적으면 적게): 처음 듣는 재밌는 말(주목), 투자 판단에 꼭 필요한 말(필독), 엄중하거나 경고 신호인 말(경고). 중요도가 낮은 말로 채우지 않는다. 중요한 것부터 적는다. 요약하지 말고 원문 발언을 그 말 그대로 **한국어로 번역**한다(일본어·영어 원문을 그대로 두지 않는다), "~다" 체. n 은 그 말이 나온 qa 의 번호(1부터, 발표 부분이면 0). core 와 같은 말을 되풀이하지 않는다.
- qa 는 질의응답 부분에서 중요한 것부터 최대 10개. 인사·절차 문답은 뺀다. 질문한 애널리스트 이름은 쓰지 않는다.
- core·quotes 는 질의응답만 보지 말고 **경영진 발표까지 전체**에서 고른다. 질문이 안 나왔어도 회사가 발표에서 새로 내놓거나 힘준 이야기(새 사업·신제품·새 품목·AI·주주환원·전망 변경 등)는 빠뜨리지 않는다. 발표에서 고른 quotes 는 n 을 0 으로 둔다.
- core 에는 실적·가이던스 숫자를 다시 적지 않는다(실적 탭에 이미 있다). 회사가 무엇을 강조·걱정·바꿨는지, 질문이 어디에 몰렸는지를 쓴다.
- shift 에서 지난 분기를 "제공된 요약"·"앞선 자료" 처럼 부르지 말고 "지난 분기"·"3Q26" 처럼 쓴다.
- tone 은 투자 판단에 중요한 주제 3~6개. lv: g=자신 있음(낙관·확신), n=중립, w=자신 없음(신중·우려·불확실).
- 주제 이름은 짧게. 아래 지난 분기 주제와 같은 이야기면 **반드시 그 이름을 그대로** 쓴다.
- 영어 낱말을 그대로 두지 말고 한국어로 옮긴다(guidance→가이던스, headwind→역풍, demand→수요, margin→마진). 제품·회사·사람 이름만 원문 표기를 살린다.
- 원문이 실적 콜 대본이 아니면 {{"none": true}} 만 답한다.

지난 분기 주제와 톤:
{prior}

경영진 발표:
{prep}

질의응답:
{qa}
"""

MON = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def page_text(raw):
    body = re.sub(r"(?is)<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", raw)
    body = re.sub(r"(?i)<br\s*/?>|</p>|</h\d>|</li>|</div>", "\n", body)
    t = html.unescape(re.sub(r"<[^>]+>", " ", body))
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t)


def split_call(t):
    """대본 → (경영진 발표, 질의응답). 못 가르면 ('', '')."""
    i = t.find("Full Conference Call Transcript")
    if i < 0:
        m = re.search(r"\n\s*Operator\s*:", t) or re.search(r"\n\s*Operator\b", t)   # IR 대본은 콜론 없이 줄머리에
        i = m.start() if m else -1
    if i < 0:
        return "", ""
    t = t[i:]
    end = re.search(r"\n\s*(?:Should you invest|Read Next|Premium Investing Services|Motley Fool Returns|Related Articles)", t)
    if end:
        t = t[:end.start()]
    # 인사말에도 "질문은 발표 뒤에" 가 나온다(애플 12/12) — 앞 2,000자 뒤에서, '첫 질문'을 먼저 찾는다
    m = None
    for pat in (r"(?i)(?:our|the|your) first question|first question (?:comes|is|will)",
                r"(?i)question[- ]and[- ]answer|q\s*&\s*a (?:session|portion)|open (?:up )?(?:the (?:call|line|floor) )?(?:for|to) questions"):
        m = next((x for x in re.finditer(pat, t) if x.start() >= 2000), None)
        if m:
            break
    if not m:
        return "", ""
    return t[:m.start()].strip(), t[m.start():].strip()


def call_date(raw):
    """원문 페이지의 DATE 칸(콜 날짜) — 주소 날짜는 글이 올라온 날이라 며칠 늦을 수 있다. 못 읽으면 None."""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw))
    m = re.search(r"\bDATE (?:[A-Za-z]+\.?, )?([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (20\d{2})", t)
    if m and m.group(1).lower() in MON:
        try:
            return date(int(m.group(3)), MON[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            pass
    return None


def load(path, code):
    """회사 파일. 판이 다르면(VER) 옛 칸을 버린다 — 12/12 분기 이름 고침(발표일 − 90일 → 회계 분기 표기)으로
    같은 원문이 다른 분기에 붙어 있을 수 있다. 버린 칸은 이번 판 정리에서 다시 찬다."""
    try:
        cur = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    if cur.get("v") != VER:
        cur = {"code": code, "events": []}
    return cur



def _cap(code, _c={}):
    """시총(달러 bn) — 정리 차례용. 모르면 0."""
    if not _c:
        try:
            rows = json.loads((Path(__file__).resolve().parent / "data" / "earnings_us.json").read_text(encoding="utf-8"))["rows"]
            for r in sorted(rows, key=lambda r: r["date"]):        # 미국 시총은 일정 줄에 있다(scrape_qa_us.targets 와 같게)
                if isinstance(r.get("cap"), (int, float)) and r["cap"] > 0:
                    _c["us:" + r["code"]] = r["cap"]
        except (OSError, ValueError):
            _c["_"] = 0
    v = _c.get("us:" + code)
    return v if isinstance(v, (int, float)) else 0

# 12/12 회원님 "미국은 소비재·B2C·인터넷 플랫폼(로블록스·에어비앤비·스포티파이·앱러빈·유니티) 시총 5조 원 이상부터 다"
# — 이 회사들을 먼저 정리한다. 나스닥 분류의 '경기소비재'에는 B2B(결제망·지수·포장재·기계)도 섞여 있어 업종으로 거른다.
NET = set("""GOOGL GOOG META AAPL AMZN RBLX APP U PINS SNAP RDDT MTCH DUOL EA TTWO ROKU ETSY EBAY CHWY PDD BABA JD SE MELI
CPNG SHOP DKNG PYPL XYZ HOOD Z ZG CVNA YELP TRIP EXPE BKNG LYFT GRAB NU SPOT NFLX UBER DASH ABNB TCOM BIDU NTES TME BILI
WB FUTU SOFI AFRM CART TOST BMBL IAC GDDY WIX SONY CLX""".split())
B2B = ("Business Services", "Professional Services", "Containers/Packaging", "Industrial Machinery", "Paints/Coatings",
       "Specialty Chemicals", "Miscellaneous manufactur", "Air Freight", "Farming", "Advertising", "Electrical Products",
       "Trucking", "Marine", "Transportation", "Oil", "Rental", "Office Equipment", "Building Products", "Metal Fabrications", "Industrial Specialties", "Engineering")
MIN_CAP = 3.5                     # 십억 달러 — 5조 원쯤


def consumer(code, _c={}):
    if not _c:
        try:
            x = json.loads((Path(__file__).resolve().parent / "data" / "caps.json").read_text(encoding="utf-8"))
            sec, ind = x.get("sectors", {}), x.get("industries", {})
            for k, v in sec.items():
                if k.startswith("us:") and v in ("Consumer Discretionary", "Consumer Staples") \
                        and not any(b in (ind.get(k) or "") for b in B2B):
                    _c[k[3:]] = 1
        except (OSError, ValueError):
            pass
        _c["_"] = 1
    return (code in NET or code in _c) and _cap(code) >= MIN_CAP


def main():
    only = [a for a in sys.argv[1:] if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", a)]
    if not shutil.which("codex") and ai_seg.ENGINE == "codex":
        print("codex CLI 가 없다 — 아무것도 안 한다.")
        return
    src = json.loads(SRC.read_text(encoding="utf-8"))
    try:
        led = json.loads(LEDGER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        led = {}
    if led.get("v") != VER:
        led = {"v": VER, "asked": {}, "fail": {}}
    DIR.mkdir(exist_ok=True)
    names, alias = src.get("names") or {}, src.get("alias") or {}
    todo = []
    for code, docs in (src.get("docs") or {}).items():
        if only and code not in only:
            continue
        for d in sorted(docs, key=lambda d: qkey(d["q"]), reverse=True)[:BACK]:
            key = code + "|" + d["q"] + "|" + d["url"].rstrip("/").rsplit("/", 1)[-1][-60:]
            if key in led["asked"] and not only:
                continue
            if (led["fail"].get(key) or 0) >= 3 and not only:
                continue
            todo.append((-qkey(d["q"]), code, d, key))
    jobs = {}
    for it in todo:
        jobs.setdefault(it[1], []).append(it)
    jobs = sorted((sorted(v, key=lambda x: x[0], reverse=True) for v in jobs.values()), key=lambda v: (not consumer(v[-1][1]), v[-1][0], -_cap(v[-1][1]), v[-1][1]))   # 소비재·B2C·인터넷(5조 원↑) 먼저, 같은 분기면 시총 큰 회사부터(12/12)
    print(f"미국 컨콜 정리 대상 {len(todo)}건 · {len(jobs)}곳 · 엔진 {ai_seg.ENGINE} {os.environ.get('CODEX_MODEL', '')}")
    if todo:
        try:
            ai_seg.claude("OK 라고만 답하라.")
        except ai_seg.Limited as e:
            print(f"  ! 쓸 수 있는 AI 가 없다 — 멈춘다: {e}"[:300])
            todo, jobs = [], []
        except Exception as e:                              # noqa: BLE001
            print(f"  ! 시험 질문 실패 — 멈춘다: {e!r}"[:300])     # 모델 이름이 안 맞는 등 — 한 건씩 계속 실패하지 않게
            todo, jobs = [], []
    lock = threading.Lock()
    cnt = {"calls": 0, "ok": 0, "stop": False}
    t0 = time.time()

    def one(item):
        _k, code, d, key = item
        with lock:
            if cnt["stop"] or (not only and (time.time() - t0 > SECS or cnt["calls"] >= MAX_CALLS)):
                return
        if d.get("src") == "ir" and d.get("kind") == "pdf":     # 회사 IR 의 공식 대본 PDF(scrape_qa_us_ir.py)
            import scrape_qa_jp as J
            raw = J.doc_text(d, pages=80)
            prep, qa = split_call("\n" + raw) if raw else ("", "")
        else:
            raw = get(d["url"])
            prep, qa = split_call(page_text(raw)) if raw else ("", "")
        if len(qa) < 1500:
            with lock:
                led["fail"][key] = (led["fail"].get(key) or 0) + 1
            print(f"  {code} {d['q']}: 대본을 못 읽음({len(raw):,}자)")
            return
        path = DIR / f"us_{code}.json"
        with lock:
            cur = load(path, code)
            cnt["calls"] += 1
        prompt = PROMPT.format(name=names.get(code, code), code=code, fq=d.get("fq", ""), q=d["q"],
                               prior=prior_text(cur["events"], d["q"]), prep=prep[:PREP_CHARS], qa=qa[:QA_CHARS])
        try:
            ans = ai_seg.claude(prompt)
        except ai_seg.Limited as e:
            print(f"  ! 한도·로그인 — 여기서 멈춘다: {e}"[:300])
            with lock:
                cnt["stop"] = True
                led["limited"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            return
        except Exception as e:                              # noqa: BLE001
            print(f"  ! {code} {d['q']} {e!r}"[:200])
            with lock:
                led["fail"][key] = (led["fail"].get(key) or 0) + 1
            return
        text = prep[:PREP_CHARS] + "\n" + qa[:QA_CHARS]
        got, why = clean(parse(ans), _norm(text))
        if only:
            print(f"  [{code} {d['q']}] 발표 {len(prep):,}자 · 질의응답 {len(qa):,}자 · 답 {len(ans):,}자")
            print(ans[:3000])
        cd = call_date(raw)
        with lock:
            led["asked"][key] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            if not got:
                print(f"  {code} {d['q']}: 탈락 — {why}")
                return
            cur = load(path, code)
            ev = {"q": d["q"], "date": (cd.isoformat() if cd and cd <= date.fromisoformat(d["date"]) else d["date"]),
                  "src": [d["url"]], "title": f"{d.get('fq', '')} Earnings Call",
                  **{k: v for k, v in got.items() if k not in ("dropped", "period")}}
            cur["events"] = sorted([e for e in cur["events"] if e["q"] != ev["q"] and e.get("src") != ev["src"]] + [ev], key=lambda e: qkey(e["q"]), reverse=True)
            cur["name"] = names.get(code, cur.get("name", ""))
            cur["v"] = VER
            blob = json.dumps(cur, ensure_ascii=False, separators=(",", ":"))
            path.write_text(blob, encoding="utf-8")
            for a in alias.get(code, []):                   # GOOGL 도 같은 내용으로
                (DIR / f"us_{a}.json").write_text(blob.replace(f'"code":"{code}"', f'"code":"{a}"', 1), encoding="utf-8")
            cnt["ok"] += 1
        print(f"  ✓ {code} {d['q']} 문답 {len(got['qa'])} · 톤 {len(got['tone'])} · 숫자 탈락 {got['dropped']}")

    def company(items):
        for it in items:
            one(it)

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(company, jobs))
    more = not cnt["stop"] and (cnt["calls"] >= MAX_CALLS or time.time() - t0 > SECS)
    try:
        Path(os.environ.get("GITHUB_OUTPUT", "/dev/null")).open("a").write(f"more={1 if more else 0}\n")
    except OSError:
        pass
    led["ts"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    LEDGER.write_text(json.dumps(led, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    u = ai_seg.USED
    print(f"미국 컨콜 정리: 물어본 {cnt['calls']} · 실은 {cnt['ok']} · 토큰 {u['in']:,}")


if __name__ == "__main__":
    main()
