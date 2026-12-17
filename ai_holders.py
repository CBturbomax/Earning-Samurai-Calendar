# -*- coding: utf-8 -*-
"""주요 주주 표 — **바뀐 회사만** AI 로 다시 정리한다. data/holders_watch.json 의 changed → data/holders.json.

scrape_holders_watch.py 가 새 공시를 찾아 원자료를 받아 두면, 여기서 그 원자료 + 지금 표 + 규칙(RULES, 손으로 뜰 때 쓴
COMMON 규칙 그대로)을 주고 같은 꼴의 {asof, rows, mg} JSON 만 받는다. 엔진은 ai_seg.claude(계정 전환 가드 _guard ·
한도면 1번 → 2번 → Codex). 의도 docs/intent/shareholders.md, 설명 docs/notes/screen.md 「주요 주주 표」.

**AI 가 준 숫자를 그대로 믿지 않는다.** 걸리면 그 회사는 옛 값 그대로 두고 로그만 남긴다.
  - 지분율 0~100, 줄 합 ≤ 100.5, 줄 ≤ 8, 날짜 YYYY-MM-DD, d 는 ±100 안
  - 묶음 줄(mm) 구성원 합이 묶음 % 와 0.3 안 (경영진 합계 mg 도 사람별 % 가 다 있으면 같은 잣대)
  - 지금 표의 창업자 일가 줄(f:1)은 이름·묶음이 그대로 남아 있어야 한다(숫자만 원자료로 고친다)
  - 줄의 지분율은 원자료(또는 지금 표)에 있는 숫자여야 한다(반올림 0.05 안) — 자사주·묶음 합·mg 는 나눗셈·합이라 뺀다

    python ai_holders.py              # changed 회사 전부(예산 안에서)
    python ai_holders.py jp:6098      # 몇 회사만 — 물은 것·받은 것을 찍는다
    python ai_holders.py --raw FILE   # 원자료 JSON 을 손으로 주고 돌려 보기(시험용, 저장 안 함): {"key":..,"raw":..}
"""
import html
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "data" / "holders.json"
WATCH = HERE / "data" / "holders_watch.json"
MAX = int(os.environ.get("HOLDERS_AI_MAX", "40"))          # 한 실행에 묻는 회사 수 — 구독 한도를 아낀다
SECS = int(os.environ.get("HOLDERS_AI_SECS", "1500"))
SEC_UA = os.environ.get("SEC_UA", "Earning Samurai Calendar (cbpark@wisdomasset.co.kr)")
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
GIVE_UP = 2                                                 # 같은 원자료로 두 번 걸리면 changed 를 내린다(다음 공시 때 다시)

RULES = """## 공통 규칙 (주요 주주 표 — 회원님 의도)
회원님이 보는 이유: 실제 주인이 누구인가, 경영진·창업주가 지분을 갖고 있나. 숫자는 원문(또는 원문 두 숫자의 나눗셈)만. 모르면 빼라 — 지어내지 않는다.

### rows (많아야 8줄, 큰 순서)
- 명의만 빌려준 보관·신탁 계좌는 넣지 않는다: 日本マスタートラスト信託銀行(信託口), 日本カストディ銀行(信託口), STATE STREET BANK…, JP MORGAN CHASE BANK…, THE BANK OF NEW YORK MELLON…, SSBTC CLIENT OMNIBUS, BNYM…, GOLDMAN SACHS INTERNATIONAL, HSBC/Citi 保管口 같은 이름. 실제 주인이 아니다.
- 대신 실제 운용사는 5% 대량보유보고서(일본·한국) / 13G·13D·표의 5% 주주(미국)로 넣는다. 제출자별 가장 최근 보고서의 비율. 최근 값이 5% 미만으로 떨어진 제출자는 뺀다.
  제출자 이름은 한국어로(ブラックロック・ジャパン → 블랙록, 野村アセットマネジメント → 노무라자산운용, 三井住友トラスト・アセットマネジメント → 미쓰이스미토모트러스트AM, キャピタル・リサーチ… → 캐피털그룹, Vanguard → 뱅가드, FMR → 피델리티(FMR)).
- 창업주 본인·친족·자산관리회사·재단 = 한 줄 「〈창업주 한국어 이름〉 일가」, f:1, mm:[{n,p}] 으로 구성원별 %. 지주회사가 지배하면 「〈회사〉(〈주인〉 지배)」, f:1.
- 전략적 주주(모회사·거래처·방송사 등 실제 회사 이름)는 그대로 넣는다.
- 자사주가 1% 이상이면 「자사주」 한 줄. 임직원 지주회·ESOP 신탁이 1% 이상이면 「임직원 지주회」/「임직원 주식보상 신탁」.
- 1% 미만 줄은 넣지 않는다. d(직전 보고서 대비 %p)는 원문에 두 기간이 있을 때만.

### mg (경영진 합계)
- 일본: 有報 役員の状況 의 임원별 所有株式数 ÷ (발행주식 − 자기주식) × 100. 미국: 최신 DEF 14A "All directors and executive officers as a group" 줄(20-F 면 Item 6.E/7.A). 한국: 최대주주·특수관계인 표의 임원 줄.
- 빼는 것: 이사가 대표로 앉은 VC·PE·운용사 펀드(남의 돈), 자선 재단, 다른 친척 몫 신탁. 세는 것: 본인·가족이 지배하는 가족 LLC·LP·지주회사·신탁.
- 꼴: {"asof": "...", "p": 합계, "n": 사람 수, "mm": [{"n": "직함 이름", "p": x} 또는 {"n": ..., "lt1": true}, ... 많아야 6명 + "그 밖 N명"]}. 합계가 1% 미만이면 p 대신 "lt1": true.

### 이름
한국어 표기(일본 이름은 한국식 음차, 서양 이름도 한국어). 직함은 원문에서 확인한 것, 모르면 「이사」「임원」."""

TASK = """너는 주요 주주 표를 고치는 사람이다. 아래 [지금 표]는 예전에 손으로 뜬 것이고, [원자료]는 그 뒤 새로 받은 공시다.
[규칙]대로 표를 다시 정리해 JSON 하나만 답하라(설명·코드블록 없이).

- 꼴: {"asof": "YYYY-MM-DD", "rows": [{"n": 이름, "p": %, "d"?: %p, "f"?: 1, "mm"?: [{"n","p"}], "m"?: 묶음 설명, "i"?: 1, "new"?: 1, "v"?: 의결권%}], "mg": {...} 또는 null}
- asof = 표의 기준일(가장 새 원자료의 기준일·제출일). 날짜를 모르면 지금 표의 asof 를 그대로.
- **원자료에 없는 것은 지금 표 값을 그대로 둔다.** 원자료로 확인되는 숫자만 고친다. 숫자를 지어내지 않는다.
- 지금 표의 f:1 줄(창업자 일가·지주회사)은 이름·묶음(m·mm 구성)을 그대로 두고, 원자료로 확인될 때만 숫자를 고친다.
- 원자료에 경영진 지분이 없으면 mg 는 지금 표의 mg 를 그대로 돌려준다. 지금 표에도 없으면 null.
- 새 5% 보고가 최근 값 5% 미만이면 그 제출자 줄은 뺀다(지금 표에 있어도).
- 같은 운용사 그룹이 조직을 바꿔 다른 이름으로 낸 보고(예: The Vanguard Group 0% → Vanguard Capital Management 7.48%)는 최근 보고를 쓴다.
- 확신이 없어 표를 고칠 수 없으면 {"skip": "까닭"} 만 답하라.

[규칙]
{rules}

[회사] {key} {name}

[지금 표]
{cur}

[원자료 — {kind}]
{raw}
"""


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(p, obj, compact=True):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else None), encoding="utf-8")
    tmp.replace(p)


# ───────────────────────── 원자료 만들기 ─────────────────────────
def sec(url, timeout=60):
    import urllib.request
    time.sleep(0.15)
    req = urllib.request.Request(url, headers={"User-Agent": SEC_UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def html_text(s):
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)</t[dh]\s*>", " | ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"(\s*\|\s*)+\n", "\n", s)
    return re.sub(r"\n\s*\n+", "\n", s)


OWN = re.compile(r"(?i)security ownership of (certain )?beneficial owners|beneficial ownership of (our )?(common stock|"
                 r"securities|shares)|stock ownership of|principal (share|stock)holders|major shareholders|share ownership")


def ownership_part(text, size=20000):
    """주총 안내서·20-F 본문에서 소유 표 부분만 — 제목 자리 여럿 중 뒤따르는 글에 % 가 가장 많은 곳."""
    best, at = -1, None
    for m in OWN.finditer(text):
        w = text[m.start(): m.start() + size]
        sc = w.count("%") + 3 * len(re.findall(r"(?i)as a group|5%|more than five percent", w))
        if sc > best:
            best, at = sc, m.start()
    if at is None:
        return ""
    return text[max(0, at - 300): at + size]


def proxy_doc(p):
    """접수 폴더에서 본문 HTML 하나 — 가장 큰 .htm(목차·첨부 빼고)."""
    href = p.get("href") or ""
    base = href.rsplit("/", 1)[0]
    j = json.loads(sec(base + "/index.json"))
    items = [i for i in j["directory"]["item"] if re.search(r"\.html?$", i["name"], re.I) and "index" not in i["name"]]

    def size(i):
        try:
            return int(i.get("size") or 0)
        except ValueError:
            return 0
    items.sort(key=lambda i: (bool(re.search(r"(?i)def14a|proxy|20-?f", i["name"])), size(i)), reverse=True)
    if not items:
        return ""
    return sec(f"{base}/{items[0]['name']}", 120).decode("utf-8", "replace")


def raw_for(key, w):
    """회사 원자료 → (종류, 글). 미국은 본문에서 소유 표 부분을 잘라 넣는다."""
    if key.startswith("jp:"):
        j = w.get("jp") or {}
        if not j.get("big5") and not j.get("major"):
            return "edinetdb", ""
        return "edinetdb JSON (big5 = 5% 대량보유 보고 제출자별 가장 최근 · r=保有割合% · dt=제출일 · h=공동보유자 / " \
               "major = 有報 大株主 표 · p=持株比率%)", json.dumps({"big5": j.get("big5"), "major": j.get("major")},
                                                                 ensure_ascii=False, indent=1)
    if key.startswith("kr:"):
        k = w.get("kr") or {}
        if not k.get("hyslr") and not k.get("big5"):
            return "OpenDART", ""
        return "OpenDART JSON (hyslr = 최대주주·특수관계인 현황 · trmend_posesn_stock_qota_rt=기말 지분율% / " \
               "big5 = 5% 대량보유 보고자별 최근 · stkrt=보유비율% / exctv = 임원 현황)", \
            json.dumps({"hyslr": k.get("hyslr"), "big5": k.get("big5"), "exctv": k.get("exctv")}, ensure_ascii=False, indent=1)
    u = w.get("us") or {}
    parts = []
    p = u.get("proxy")
    if p:
        try:
            part = ownership_part(html_text(proxy_doc(p)))
        except Exception as e:                                               # noqa: BLE001
            part = ""
            print(f"    {key}: 본문 못 받음({type(e).__name__}: {str(e)[:80]})")
        if part:
            parts.append(f"■ {p['form']} (제출 {p['date']}, 접수 {p['acc']}) — 소유 표 부분\n{part}")
    sch = [s for s in (u.get("sched") or []) if not p or s["date"] >= p["date"]]
    if sch:
        parts.append("■ 그 뒤 13D/13G (제출일 · 서식 · 보고자 · 지분율% · 기준일)\n" + "\n".join(
            f"{s['date']} · {s['form']} · {s.get('who', '?')} · {s.get('pct', '?')} · {s.get('ev', '')}" for s in sch))
    return "SEC EDGAR", "\n\n".join(parts)


# ───────────────────────── 검사 ─────────────────────────
def nums_in(*objs):
    out = set()
    for o in objs:
        s = o if isinstance(o, str) else json.dumps(o, ensure_ascii=False)
        for x in re.findall(r"(?<![\d.])\d{1,3}(?:\.\d+)?(?![\d])", s):
            try:
                out.add(float(x))
            except ValueError:
                pass
    return out


def traced(p, pool):
    return any(abs(p - x) <= 0.051 for x in pool)


def check(new, old, raw):
    """새 표 검사 — 통과하면 None, 걸리면 까닭."""
    rows = new.get("rows")
    if not isinstance(rows, list) or not rows:
        return "줄 없음"
    if len(rows) > 8:
        return f"줄 {len(rows)}개 — 8개 넘음"
    if not DATE.match(str(new.get("asof") or "")):
        return f"asof 날짜 꼴 아님({new.get('asof')!r})"
    pool = nums_in(raw, old)
    tot = 0.0
    for r in rows:
        p, n = r.get("p"), r.get("n")
        if not n or not isinstance(p, (int, float)) or not 0 < p <= 100:
            return f"지분율·이름 이상: {r}"
        tot += p
        d = r.get("d")
        if d is not None and (not isinstance(d, (int, float)) or abs(d) > 100):
            return f"변화 이상: {r}"
        if r.get("v") is not None and not (isinstance(r["v"], (int, float)) and 0 < r["v"] <= 100):
            return f"의결권 이상: {r}"
        mm = r.get("mm")
        if mm:
            if not all(isinstance(m.get("p"), (int, float)) and 0 <= m["p"] <= 100 for m in mm):
                return f"묶음 구성원 % 이상: {n}"
            s = sum(m["p"] for m in mm)
            if abs(s - p) > 0.3:
                return f"묶음 합 {s:.2f} ≠ {p} ({n})"
            bad = [m for m in mm if m["p"] >= 0.1 and not traced(m["p"], pool)]
            if bad:
                return f"원자료에 없는 숫자(묶음 {n}): {bad[0]}"
        elif "자사주" not in n and not traced(p, pool):
            return f"원자료에 없는 숫자: {n} {p}"
    if tot > 100.5:
        return f"합 {tot:.1f}% — 100.5 넘음"
    names = {r["n"] for r in rows if r.get("f")}
    for r in (old or {}).get("rows") or []:
        if r.get("f") and r["n"] not in names:
            return f"창업자 줄이 사라지거나 이름이 바뀜: {r['n']}"
    mg = new.get("mg")
    if mg is not None:
        if not isinstance(mg, dict):
            return "mg 꼴 아님"
        if mg.get("asof") and not DATE.match(str(mg["asof"])):
            return "mg asof 날짜 꼴 아님"
        if "p" in mg and not (isinstance(mg["p"], (int, float)) and 0 <= mg["p"] <= 100):
            return f"mg 지분율 이상: {mg.get('p')}"
        if "p" not in mg and not mg.get("lt1"):
            return "mg 에 p 도 lt1 도 없음"
        mm = mg.get("mm") or []
        if len(mm) > 7:
            return "mg 사람 줄 7개 넘음"
        if mm and "p" in mg and all(isinstance(m.get("p"), (int, float)) for m in mm) and not any(m.get("lt1") for m in mm):
            s = sum(m["p"] for m in mm)
            if abs(s - mg["p"]) > 0.3:
                return f"mg 사람별 합 {s:.2f} ≠ {mg['p']}"
    return None


def parse(ans):
    a = ans.strip()
    a = re.sub(r"^```(?:json)?\s*|\s*```$", "", a)
    m = re.search(r"\{.*\}", a, re.S)
    if not m:
        raise ValueError("JSON 없음")
    return json.loads(m.group(0))


def names():
    out = {}
    try:
        for r in json.loads((HERE / "data" / "earnings.json").read_text(encoding="utf-8"))["rows"]:
            out["jp:" + r["code"]] = r.get("name") or ""
    except (OSError, ValueError, KeyError):
        pass
    return out


def build(key, cur, raw_kind, raw, nm=""):
    return (TASK.replace("{rules}", RULES).replace("{key}", key).replace("{name}", nm)
            .replace("{cur}", json.dumps(cur or {}, ensure_ascii=False)).replace("{kind}", raw_kind)
            .replace("{raw}", raw))


def one(key, cur, raw_kind, raw, nm="", verbose=False):
    """한 회사 묻고 검사 → (새 항목 | None, 까닭)."""
    import ai_seg
    prompt = build(key, cur, raw_kind, raw, nm)
    if verbose:
        print(f"--- 물음 {len(prompt):,}자 ---\n{prompt[-3000:]}\n---")
    ans = ai_seg.claude(prompt)
    if verbose:
        print(f"--- 답 ---\n{ans}\n---")
    try:
        new = parse(ans)
    except ValueError as e:
        return None, f"답을 못 읽음({e}): {ans[:120]!r}"
    if new.get("skip"):
        return None, f"AI 가 건너뜀: {new['skip']}"
    why = check(new, cur, raw)
    if why:
        return None, why
    out = dict(cur or {})
    if new["asof"] != out.get("asof"):
        if out.get("asof"):
            out["prev"] = out["asof"]
        out["asof"] = new["asof"]
    out["rows"] = new["rows"]
    if new.get("mg") is not None:
        out["mg"] = new["mg"]
    return out, "ok"


def engine_ok():
    import ai_seg
    if ai_seg.ENGINE == "codex":
        return bool(shutil.which("codex"))
    return bool(shutil.which("claude") and (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("CLAUDE_CODE_REMOTE")))


def main():
    args = sys.argv[1:]
    if not engine_ok():
        print("claude CLI 나 CLAUDE_CODE_OAUTH_TOKEN 이 없다 — 아무것도 안 한다.")
        return
    import ai_seg
    if "--raw" in args:                                  # 시험: 원자료를 손으로 준다, 저장 안 함
        t = json.loads(Path(args[args.index("--raw") + 1]).read_text(encoding="utf-8"))
        cur = (load(SRC, {}).get("co") or {}).get(t["key"]) if "cur" not in t else t["cur"]
        kind, raw = raw_for(t["key"], t["raw"])
        new, why = one(t["key"], cur, kind, raw, t.get("name", ""), verbose=True)
        print(f"결과: {why}\n{json.dumps(new, ensure_ascii=False, indent=1) if new else ''}")
        return
    only = {a for a in args if ":" in a}
    src = load(SRC, {})
    co = src.setdefault("co", {})
    w = load(WATCH, {})
    wco = w.get("co") or {}
    todo = [k for k, v in wco.items() if (v.get("changed") or k in only) and (not only or k in only)
            and (k in only or not k.startswith("jp:"))]   # 일본은 주간 세션 몫(tools/ai/HOLDERS_JP_WEEK.md)
    todo.sort(key=lambda k: wco[k].get("since") or "")
    if not todo:
        print("바뀐 회사가 없다.")
        return
    nm = names()
    t0 = time.time()
    upd = fail = asked = 0
    for k in todo[:MAX]:
        if time.time() - t0 > SECS:
            print("  시간이 다 됐다 — 남은 회사는 다음 실행에서")
            break
        rec = wco[k]
        try:
            kind, raw = raw_for(k, rec)
        except Exception as e:                                               # noqa: BLE001
            print(f"  {k}: 원자료 만들기 실패({type(e).__name__}: {str(e)[:100]}) — 다음에 다시")
            continue
        if not raw.strip():
            print(f"  {k}: 원자료가 비었다 — 옛 값 유지")
            rec["changed"], rec["ai"] = False, {"ts": now_iso(), "why": "원자료 없음"}
            continue
        asked += 1
        try:
            new, why = one(k, co.get(k), kind, raw, nm.get(k, ""), verbose=bool(only))
        except ai_seg.Limited as e:
            print(f"  AI 한도 — 여기서 멈춘다: {str(e)[:160]}")
            break
        except Exception as e:                                               # noqa: BLE001
            new, why = None, f"{type(e).__name__}: {str(e)[:160]}"
        if new:
            co[k] = new
            rec["changed"], rec["why"], rec["ai"] = False, [], {"ts": now_iso(), "ok": True}
            upd += 1
            print(f"  {k}: 고침 · " + " / ".join("%s %s" % (r["n"], r["p"]) for r in new["rows"][:6]))
        else:
            fail += 1
            n = (rec.get("ai") or {}).get("fails", 0) + 1
            rec["ai"] = {"ts": now_iso(), "why": why, "fails": n}
            if n >= GIVE_UP:
                rec["changed"] = False                   # 같은 원자료로 또 물어도 같다 — 다음 공시 때 다시
            print(f"  {k}: 옛 값 유지 — {why}")
    if upd:
        save(SRC, src)
    w["co"] = wco
    save(WATCH, w)
    left = sum(1 for v in wco.values() if v.get("changed"))
    print(f"물음 {asked} · 고침 {upd} · 옛 값 유지 {fail} · 남은 대기 {left} · 토큰 {ai_seg.USED}")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"updated={upd}\nmore={1 if left else 0}\n")


if __name__ == "__main__":
    main()
