"""홍콩·본토 동시 상장(A+H) 회사의 **본토(A주) 손익계산서** — 홍콩 쪽 이력이 짧은 회사의 1Q18~ 분기 실적.

회원님(12/21 우시앱텍): "중국에 상장돼 있으니 거기에도 홍콩 공시에 없는 상세 내용이 있을 것 같은데, 그런 것도 다 체크 중이지?"
CATL(03750)·헝루이(01276)·싼화(02050)처럼 홍콩 상장이 늦은 회사는 동방재부 홍콩 F10 이 상장 뒤(4Q23~)부터라
그 앞 분기가 비어 있었다. 같은 회사의 본토 정기보고서(1분기·반기·3분기·연간 누계)는 상장 때부터 다 있다.

소스: 동방재부 `RPT_F10_FINANCE_GINCOME`(본토 F10 손익계산서, 누계, 위안). 짝 목록은 동방재부 A+H 비교표
(push2 clist fs=b:DLMK0101 — f12 홍콩 코드 · f191 본토 코드)를 받아 data/ah_pairs.json 에 둔다(못 받으면 옛 목록).

결과: data/financials_cn_a.json {"v", "stocks": {"hk:03750": {"a": "300750", "ts", "cum": {"시작/끝": {항목: 위안}}}}}
항목 이름은 **홍콩 F10 과 같게** 옮긴다(build.py hk_long_fin 이 그대로 쓴다):
  营业额 = 营业总收入 · 毛利 = 营业收入 − 营业成本 · 税金 = 税金及附加 · 销售及分销费用 = 销售费用 · 行政开支 = 管理费用 ·
  研发费用 = 研发费用 · 经营溢利 = 营业利润 · 股东应占溢利 = 归属于母公司股东的净利润.
build.py 는 홍콩 F10 에 **그 해 누계가 하나도 없는 해**만 이것으로 채우고, 겹치는 기간 값이 stockanalysis 와 맞을 때만 쓴다.

    python scrape_fin_cn_a.py              # 한 바퀴(CNA_SECS 초 안에서)
    python scrape_fin_cn_a.py 03750 02359  # 몇 종목만
조용한 0건 금지: 20곳 넘게 물었는데 하나도 못 받으면 파일을 안 쓰고 실패로 끝낸다.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "financials_cn_a.json"
PAIRS = HERE / "data" / "ah_pairs.json"
SECS = int(os.environ.get("CNA_SECS", "240"))
FRESH_DAYS = 7
SINCE = "2016-01-01"
VER = 2                    # 2: 毛利에서 세금을 안 뺀다(12/24) — 회사가 적는 毛利率·홍콩 F10 의 毛利 와 같은 정의(견준 3,422칸 중 3,162칸). 본업 이익은 税金 을 따로 뺀다
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
API = ("https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_FINANCE_GINCOME"
       "&columns=REPORT_DATE,REPORT_TYPE,TOTAL_OPERATE_INCOME,OPERATE_INCOME,OPERATE_COST,OPERATE_TAX_ADD,SALE_EXPENSE,"
       "MANAGE_EXPENSE,RESEARCH_EXPENSE,OPERATE_PROFIT,PARENT_NETPROFIT"
       "&pageNumber=1&pageSize=100&sortTypes=-1&sortColumns=REPORT_DATE&source=F10&client=PC&filter=")
AH = ("https://push2.eastmoney.com/api/qt/clist/get?pn={pn}&pz=100&po=1&np=1&fltt=2&invt=2&fid=f12"
      "&fs=b:DLMK0101&fields=f12,f191")


def get_json(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=25) as r:
        return json.loads(r.read())


def refresh_pairs():
    """A+H 짝 목록을 다시 받는다. 못 받거나 너무 적으면 옛 목록을 그대로 쓴다."""
    try:
        old = json.loads(PAIRS.read_text(encoding="utf-8")).get("pairs", {})
    except (OSError, ValueError):
        old = {}
    got = {}
    try:
        for pn in range(1, 6):
            d = (get_json(AH.format(pn=pn)).get("data") or {})
            rows = d.get("diff") or []
            for r in rows:
                h, a = str(r.get("f12") or ""), str(r.get("f191") or "")
                if h.isdigit() and a.isdigit() and len(a) == 6:
                    got["hk:" + h.zfill(5)] = a
            if len(got) >= (d.get("total") or 0) or not rows:
                break
    except Exception as e:                                    # noqa: BLE001
        print(f"  A+H 목록 못 받음: {str(e)[:120]} — 옛 목록 {len(old)}곳", flush=True)
    if len(got) >= max(100, len(old) * 0.8):
        PAIRS.write_text(json.dumps({"source": "동방재부 A+H 비교(push2 clist fs=b:DLMK0101 · f12=H, f191=A)",
                                     "asof": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                                     "pairs": dict(sorted(got.items()))}, ensure_ascii=False, indent=0), encoding="utf-8")
        return got
    return old


def secu(a):
    return a + (".SH" if a[0] in "69" else ".BJ" if a[0] in "48" else ".SZ")


def fetch(a):
    f = '(SECUCODE="%s")(REPORT_DATE>=\'%s\')' % (secu(a), SINCE)
    j = get_json(API + urllib.parse.quote(f))
    if not j.get("success", True) and j.get("code") not in (9201,):      # 9201 = 자료 없음
        raise RuntimeError(j.get("message"))
    return (j.get("result") or {}).get("data") or []


def cum_of(rows):
    """누계 행 -> {"YYYY-01-01/끝": {항목: 위안}}. 본토 회사는 회계연도가 달력 해다."""
    out = {}
    for r in rows:
        en = (r.get("REPORT_DATE") or "")[:10]
        if len(en) != 10 or en[5:] not in ("03-31", "06-30", "09-30", "12-31"):
            continue
        rev = r.get("TOTAL_OPERATE_INCOME") or r.get("OPERATE_INCOME")
        if rev is None:
            continue
        v = {"营业额": float(rev)}
        oi, oc = r.get("OPERATE_INCOME"), r.get("OPERATE_COST")
        if oi is not None and oc is not None:
            v["毛利"] = float(oi) - float(oc)
            v["税金"] = float(r.get("OPERATE_TAX_ADD") or 0)
        for src, dst in (("SALE_EXPENSE", "销售及分销费用"), ("MANAGE_EXPENSE", "行政开支"), ("RESEARCH_EXPENSE", "研发费用"),
                         ("OPERATE_PROFIT", "经营溢利"), ("PARENT_NETPROFIT", "股东应占溢利")):
            if r.get(src) is not None:
                v[dst] = float(r[src])
        out[f"{en[:4]}-01-01/{en}"] = v
    return out


def main():
    try:
        db = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        db = {}
    st = db.setdefault("stocks", {})
    pairs = refresh_pairs()
    only = ["hk:" + x.zfill(5) for x in sys.argv[1:]]
    now = datetime.now(timezone.utc)
    keys = only or sorted(pairs, key=lambda k: (st.get(k) or {}).get("ts", ""))
    t0, asked, got, err = time.time(), 0, 0, 0
    for k in keys:
        if time.time() - t0 > SECS:
            break
        a = pairs.get(k)
        if not a:
            continue
        old = st.get(k) or {}
        if not only and old.get("v") == VER and old.get("ts") and \
                (now - datetime.fromisoformat(old["ts"])).days < FRESH_DAYS:
            continue
        asked += 1
        try:
            rows = fetch(a)
        except Exception as e:                                # noqa: BLE001
            err += 1
            if err <= 5:
                print(f"  {k} {a}: {str(e)[:120]}", file=sys.stderr, flush=True)
            time.sleep(1)
            continue
        cum = cum_of(rows)
        st[k] = {"v": VER, "a": a, "ts": now.isoformat(timespec="minutes"), "cum": cum}
        if cum:
            got += 1
        if only:
            ys = sorted(cum)
            print(k, a, len(cum), ys[:2], ys[-2:])
        time.sleep(0.4)
    print(f"본토 손익계산서: 물음 {asked:,} · 받음 {got:,} · 오류 {err:,} · {time.time() - t0:.0f}초", flush=True)
    if asked >= 20 and got == 0:
        print("::error::하나도 못 받았다 — 동방재부가 막았거나 응답 형식이 바뀌었다. 파일을 안 쓴다.", flush=True)
        sys.exit(1)
    db.update(v=VER, asof=now.strftime("%Y-%m-%d %H:%M UTC"))
    OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {OUT.name} {len(st):,}종목", flush=True)


if __name__ == "__main__":
    main()
