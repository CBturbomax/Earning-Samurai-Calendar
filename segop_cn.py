# -*- coding: utf-8 -*-
"""본토(A주) 동시 상장 회사의 사업부별 매출총이익 — 본토 반기·연간 보고서 主营业务分产品(매출·원가) (12/25).

홍콩 공고에는 '부문이 하나' 라고 적고 끝내는 회사가 본토 보고서에는 제품마다 매출과 원가를 적는다(CATL 동력배터리·ESS).
소스: 동방재부 F10 `RPT_F10_FN_MAINOP`(본토 정기보고서를 옮긴 표, 누계, 위안). 하반기 = 연간 − 상반기.

    python segop_cn.py           # 받아서 data/segop_cn.json 에 쌓는다(numbers.yml)
    records()                    # segop.build 의 RAW — 손값·미국·일본 다음 차례

**틀린 값보다 빈칸**: 이름표(MAP)에 없는 제품이 매출의 0.5% 를 넘거나, 줄 합(내부거래 상계 포함)이 그 기간 회사 매출과 1% 넘게 다르거나,
**이익 합이 본토 손익계산서의 매출총이익(financials_cn_a.json)과 매출의 1% 넘게 다르면** 그 기간은 안 싣는다(12/25 전수: 359칸 맞고 22칸이 걸렸다 —
CATL 2023~24 는 보증비를 원가로 옮기며 상반기는 옛 기준, 연간은 새 기준이라 하반기가 5조 원 틀렸다). 원가가 한 줄만 비면(작은 '기타' 줄) 회사 매출총이익에서 나머지를 뺀다. 하반기는 상반기와 줄 이름이 같을 때만 뺀다. 지역·합계·'其中'(속 갈래) 줄은 안 읽는다.
새 회사는 MAP 에 이름표를 적으면 들어온다 — 이름은 매출 그림(D.seg)의 것을 따른다.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "segop_cn.json"
SECS = int(os.environ.get("SEGOP_CN_SECS", "150"))
API = "https://datacenter.eastmoney.com/securities/api/data/v1/get?"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
ELIM = re.compile(r"抵[销消]|平衡项目")
SUB = re.compile(r"^其中")
ETC = "其他|其它|租赁"

# 종목: (표 갈래 2=제품·1=업종, 이익 이름, [(화면 이름, 줄 이름 정규식)…], 버릴 줄(같은 돈을 딴 눈금으로 다시 적은 것)) — 앞의 것이 이긴다
GP = "매출총이익"
MAP = {
    "hk:03750": (2, GP, [("동력배터리", "动力电池"), ("에너지저장(ESS)", "储能"), ("배터리 소재·광물", "材料|矿产"), ("기타", ETC)], ""),    # 소재·재활용·광물은 해마다 갈래가 달라(하나 → 둘 → 하나) 한 줄로
    "hk:02475": (2, GP, [("컴퓨터 연결 및 정밀부품", "电脑"), ("소비자 전자제품", "消费性电子"), ("소비자 전자제품(컴퓨터 포함)", "消费电子"), ("자동차 전장", "汽车"), ("통신 및 데이터센터", "通讯"), ("기타", ETC)], ""),
    "hk:01276": (2, GP, [("의약품 판매", "销售商品"), ("기술이전 수익", "许可"), ("기타", ETC)], ""),
    "hk:02714": (1, GP, [("도축 및 육가공", "^屠宰"), ("양돈", "养殖"), ("무역", "贸易"), ("기타", ETC)], ""),          # 상계는 양돈에서 뺀다(양돈 → 도축 납품)
    "hk:03986": (2, GP, [("마이크로컨트롤러", "^微控制器"), ("전용 메모리 반도체", "存储"), ("센서 칩", "传感"), ("아날로그 칩", "^模拟"), ("기타", ETC)], ""),
    "hk:03606": (2, GP, [("자동차 유리", "^汽车玻璃"), ("플로트 유리·기타", "浮法|销售废料|内部抵|" + ETC)], ""),        # 플로트 유리는 거의 자체 소비 — 상계를 여기서 뺀다(매출 그림과 같은 눈금)
    "hk:01898": (2, GP, [("석탄", "^煤炭(业务|分部)"), ("화학제품", "化工(业务|分部)"), ("석탄 채굴 장비", "装备.*(业务|分部)"), ("금융", "金融(业务|分部)"), ("기타", ETC)], "商品煤|贸易煤|炼焦煤|动力煤|聚烯烃|尿素|甲醇|硝铵"),
    "hk:02384": (2, GP, [("전자회로(PCB)", "柔性线路|印刷电路|电子电路"), ("터치·표시 모듈", "触控|光电显示"), ("LED", "LED"), ("정밀부품", "精密|通信设备"), ("광모듈", "光模块"), ("기타", ETC)], ""),
    "hk:00914": (2, GP, [("시멘트(42.5급)", r"42\.5"), ("시멘트(32.5급)", r"32\.5"), ("클링커", "熟料"), ("골재", "骨料"), ("레미콘", "混凝土"), ("무역", "贸易"), ("기타", ETC)], ""),
    "hk:09980": (2, GP, [("전해질 음료", "电解质"), ("기타 음료", "其他饮料|茶饮料|非能量|饮用水"), ("에너지 음료", "能量|东鹏特饮"), ("기타", ETC)], ""),
    "hk:03296": (2, GP, [("고성능 컴퓨팅", "高性能"), ("스마트 단말", "智能终端"), ("모바일 단말", "移动终端"), ("컴퓨팅·데이터", "计算及数据"), ("신사업", "创新"), ("AIoT", "^AI[Oo]T业务"),
                         ("AIoT·자동차", "AI[Oo]T|汽车"), ("스마트폰", "智能手机"), ("태블릿", "平板"), ("노트북", "笔记本"), ("웨어러블", "穿戴"), ("서버", "服务器"), ("기타", ETC)], ""),
    "hk:00501": (1, GP, [("반도체 유통", "代理"), ("반도체 설계", "半导体设计"), ("기타", ETC)], ""),
    "hk:06613": (2, GP, [("스마트폰 및 PC", "手机与电脑"), ("스마트카 및 차량용 콕핏", "汽车"), ("스마트 헤드셋 및 웨어러블", "头显"), ("기타 스마트 단말", "其他智能终端"), ("중소형 유리·외관부품", "中小尺寸"),
                         ("대형 유리·외관부품", "^大尺寸"), ("신소재·금속 등", "新材料"), ("기타사업", ETC)], ""),
    "hk:02333": (2, GP, [("완성차", "销售汽车"), ("자동차 부품", "零配件"), ("금형·기타", "模具"), ("용역·서비스", "劳务"), ("기타 영업수입", ETC)], ""),
    "hk:09927": (2, GP, [("완성차", "整车"), ("부품·소재", "零部件|零配件"), ("기타", ETC)], ""),
    "hk:06821": (2, GP, [("소분자 CDMO", "小分子"), ("상업화 단계 CDMO", "商业化"), ("임상 단계 CDMO", "临床"), ("신흥 사업", "新兴|技术服务"), ("기타", ETC)], ""),
    "hk:03898": (2, GP, [("궤도교통 장비", "^轨道交通"), ("신흥 장비", "新产业|^新兴装备"), ("기타", ETC)], ""),
    "hk:01377": (2, GP, [("정밀 절삭공구", "刀|钻针"), ("연마 소재", "磨"), ("기능성 필름", "膜"), ("지능형 CNC 장비", "装备|自动化"), ("기타", ETC)], ""),
    "hk:03661": (2, GP, [("전원관리 칩", "电源"), ("신호체인 칩", "信号链"), ("기타", ETC)], ""),
    "hk:09995": (2, GP, [("의약품 판매", "销售商品|生物药|注射用"), ("기술이전(라이선스)", "技术授权"), ("서비스", "材料|劳务|技术服务|研发服务|" + ETC)], ""),
    "hk:03969": (1, GP, [("설계·통합", "设计集成"), ("장비 제조", "设备制造"), ("시스템 시공", "系统交付"), ("건설 도급", "工程总承包"), ("기타", "^其他")], "^轨道交通控制系统$"),
    "hk:06178": (1, "영업이익", [("중개·자산관리", "经纪和财富"), ("신용공여", "信用业务"), ("기관 증권서비스", "机构证券"), ("투자관리", "投资管理"), ("해외사업", "海外"), ("자산관리(WM)", "财富管理"), ("기업금융", "企业融资"),
                                 ("기관고객", "机构客户"), ("투자·트레이딩", "投资交易"), ("자산운용", "资产管理"), ("지분투자", "股权投资"), ("기타", ETC)], ""),
    "hk:06680": (2, GP, [("영구자석(NdFeB)", "钕铁硼"), ("원재료 판매 등", ETC)], ""),
    "hk:01513": (2, GP, [("화학 제제", "化学制剂|西药制剂"), ("원료의약품·중간체", "原料药"), ("중약 제제", "中药"), ("바이오 의약품", "生物制品"), ("진단시약·장비", "诊断"), ("기타", ETC)], ""),
    "hk:03200": (2, GP, [("드릴링 장비", "钻孔"), ("검사 장비", "检测"), ("성형 장비", "成型"), ("노광 장비", "曝光"), ("부착 장비", "贴附"), ("적층 장비", "压合"), ("기타", ETC)], ""),
    "hk:09969": (2, GP, [("의약품 판매", "药品销售|宜诺凯|奥布替尼"), ("기술이전·협력", "技术授权"), ("R&D 서비스", "研发服务"), ("기타 서비스", "检测|" + ETC)], ""),
    "hk:00548": (2, GP, [("유료도로", "通行费|收费公路"), ("환경", "^大环保"), ("기타", ETC)], ""),
    "hk:02631": (2, GP, [("탄화규소 반도체 소재 판매", "^碳化硅"), ("기타", ETC)], ""),
    "hk:01877": (2, GP, [("의약품 판매", "药品销售|制剂销售"), ("기술이전", "技术许可"), ("서비스·기타", "技术转让|技术服务|" + ETC)], ""),
    "hk:01304": (2, GP, [("MCU", "MCU"), ("ASIC", "ASIC"), ("HVIC", "HVIC"), ("IPM", "IPM"), ("MOSFET·파워IC", "功率器件"), ("기타", "传感|" + ETC)], ""),
    "hk:02715": (2, GP, [("로봇·지능제조", "机器人"), ("자동화 핵심부품", "核心部件|核心控制"), ("기타", ETC)], ""),
    "hk:02692": (2, GP, [("마이크로 구동 시스템", "^微型传动"), ("정밀 부품", "^精密(注塑|零)件"), ("정밀 금형·기타", "模具|" + ETC)], ""),
    "hk:09611": (2, GP, [("스마트휴대폰", "手机"), ("태블릿", "平板|PAD"), ("AIoT 및 기타 기기", "AIoT"), ("기타", ETC)], ""),
    "hk:01330": (2, GP, [("폐기물 처리·발전", "垃圾处理及发电|固废"), ("건설 서비스", "建造|建设服务"), ("PPP 이자수익", "利息"), ("기타", "渣灰|" + ETC)], ""),
    "hk:02493": (2, GP, [("의약품 판매", "销售商品|生物医药|抗体药物"), ("기술 수출·용역", "劳务|技术服务|授权|授予"), ("기타", ETC)], ""),
    "hk:06185": (2, GP, [("백신", "^疫苗(产品|类|销售|及相关)"), ("기술이전·CDMO", "技术转[移让]|CDMO|授予|授权|原材料|组分"), ("기타", ETC)], ""),
    "hk:06745": (2, GP, [("클로르알칼리", "氯碱"), ("C3-C4 화학", "C3C4"), ("전자화학품", "电子化学"), ("에너지", "能源"), ("기타", ETC)], ""),
    "hk:00537": (2, GP, [("전자계측기", "电子测试测量仪器$|示波器|射频|波形|电源及|万用表"), ("솔루션", "解决方案"), ("기타", ETC)], ""),
    "hk:06826": (2, GP, [("안과 제품", "^眼科"), ("의료미용·창상 제품", "美容"), ("정형외과 제품", "^骨科"), ("유착방지·지혈 제품", "防粘连"), ("재생·복원 제품", "再生"), ("기타 제품", ETC)], ""),
    "hk:00719": (2, GP, [("원료의약품", "原料药"), ("의약 중간체·기타", "中间体|" + ETC), ("완제의약품", "制剂")], ""),
    "hk:06727": (2, GP, [("AI·빅데이터 SW", "^软件产品"), ("컨설팅", "解决方案"), ("기타", "软硬|" + ETC)], ""),
    "hk:03678": (2, "부문이익", [("상품거래·위험관리", "风险管理"), ("선물중개·자산운용", "^期货经纪"), ("기타", ETC)], ""),
}
KEEP_SUB = {"hk:03969"}                       # 큰 부문의 속 갈래(其中)가 곧 화면의 사업부인 회사
NET = {"hk:02714": "양돈"}                    # 상계 줄을 이 사업부에서 뺀다


# 회사가 나중에 기준을 바꿔 다시 낸 해 — 손익계산서 자료는 새 기준, 제품별 표는 그때 낸 서류 그대로다. 두 서류가 같은 옛 기준이면 서로 빼도 된다.
# CATL: 24년 연간부터 보증비를 원가로. 23년 상반기·연간, 24년 상반기는 모두 옛 기준 → 2H23 은 옛 기준끼리 뺀다. 24년 연간(새) − 상반기(옛)는 못 뺀다.
AS_FILED = {"hk:03750": ("2023-12-31", "2024-06-30")}


def tidy(key, rows, firm=None):
    """그 보고기간의 줄들(firm: 회사 매출총이익) -> ({화면 이름: [매출, 매출총이익|None]}, 회사 매출) 또는 까닭(글)."""
    _, _, table, junk = MAP[key]
    tot = max((abs(r[4]) for r in rows if r[4]), default=0)
    v, off = {}, 0.0
    for n, rev, cost, gp, _ in rows:
        if rev is None or junk and re.search(junk, n):
            continue
        if SUB.match(n):
            if key not in KEEP_SUB:
                continue
            n = re.sub(r"^其中[:：](轨道交通控制系统-)?", "", n)
        if gp is None and cost is not None:
            gp = rev - cost
        to = next((a for a, rx in table if re.search(rx, n)), None)
        if ELIM.search(n) and key in NET:
            to = NET[key]
        elif ELIM.search(n) and to != "플로트 유리·기타":
            off += rev
            continue
        if to is None:
            if abs(rev) > .005 * (tot or 1):
                return f"모르는 줄 {n}"
            off += rev
            continue
        a = v.setdefault(to, [0.0, 0.0])
        a[0] += rev
        if ELIM.search(n):
            a[1] = None if a[1] is None else a[1] + (gp or 0)                # 상계 줄은 원가를 안 적는 때가 많다 — 아래 회사 매출총이익 대조가 거른다
        elif gp is None and abs(rev) > .001 * (tot or 1):
            a[1] = None
        elif a[1] is not None:
            a[1] += gp or 0
    if not tot or not v:
        return "매출 없음"
    if abs(sum(a[0] for a in v.values()) + off - tot) > .01 * tot:
        return "합이 매출과 다름"
    no = [n for n, a in v.items() if a[1] is None]
    if firm is not None:
        rest = firm - sum(a[1] for a in v.values() if a[1] is not None)
        if len(no) == 1 and abs(v[no[0]][0]) <= .15 * tot and -.2 <= rest / (v[no[0]][0] or 1) <= 1:
            v[no[0]][1] = rest
        elif not no and abs(rest) > .01 * tot:
            return "이익 합이 회사 매출총이익과 다름"
    return v, tot


def halves(key, rows, firm=None):
    """[[종료일, 6, {이름: [매출, 이익]}]] 와 {버린 까닭: [기간]}."""
    typ = str(MAP[key][0])
    by, why, cum = {}, {}, {}
    for t, end, *r in rows:
        if t == typ and end[5:] in ("06-30", "12-31"):
            by.setdefault(end, []).append(r)
    for end, r in by.items():
        got = tidy(key, r, None if end in AS_FILED.get(key, ()) else (firm or {}).get(end))
        if isinstance(got, str):
            why.setdefault(got, []).append(end)
        else:
            cum[end] = got[0]
    out = []
    for end in sorted(cum):
        v = cum[end]
        if end[5:] == "12-31":
            h = cum.get(end[:4] + "-06-30")
            if h is None:
                why.setdefault("상반기 없음", []).append(end)
                continue
            filed = AS_FILED.get(key, ())
            if end[:4] + "-06-30" in filed and end not in filed:
                why.setdefault("상반기와 회계 기준이 다름", []).append(end)
                continue
            if set(h) != set(v):
                if any(max(abs(h.get(n, [0])[0]), abs(v.get(n, [0])[0])) > .005 * sum(a[0] for a in v.values()) for n in set(h) ^ set(v)):
                    why.setdefault("상반기와 줄이 다름", []).append(end)
                    continue
            zero = [0.0, 0.0]
            v = {n: [v.get(n, zero)[0] - h.get(n, zero)[0], None if None in (v.get(n, zero)[1], h.get(n, zero)[1]) else v.get(n, zero)[1] - h.get(n, zero)[1]] for n in {**h, **v}}
        big = sum(a[0] for a in v.values())
        if any(a[1] is None for a in v.values()):
            why.setdefault("원가 없음", []).append(end)
        elif any(a[0] < -.01 * big for a in v.values()) and MAP[key][1] == GP:
            why.setdefault("하반기 매출이 음수", []).append(end)
        else:
            out.append([end, 6, v])
    return out, why


def gross(k, st):
    """{보고기간 끝: 본토 손익계산서의 누계 매출총이익}"""
    return {a[11:]: v["毛利"] for a, v in ((st.get(k) or {}).get("cum") or {}).items() if v.get("毛利") is not None and a[5:10] == "01-01"} if MAP[k][1] == GP else {}


def records(stocks=None, say=None):
    if stocks is None:
        stocks = json.loads(OUT.read_text(encoding="utf-8"))["stocks"]
    out, st = {}, json.loads((HERE / "data" / "financials_cn_a.json").read_text(encoding="utf-8"))["stocks"]
    for k in MAP:
        got, why = halves(k, (stocks.get(k) or {}).get("rows") or [], gross(k, st))
        names = [a for a, _ in MAP[k][2] if any(a in v for _, _, v in got)]
        if say:
            say(k, len(got), names, {a: [e[2:7] for e in b] for a, b in why.items()})
        if len(got) < 2 or len(names) < 2:
            continue
        out[k] = {"names": names, "b": MAP[k][1], "cur": "CNY", "marks": [],
                  "pts": [[e, m, [(v.get(n) or [None])[0] for n in names], [(v.get(n) or [None, None])[1] for n in names]] for e, m, v in got]}
    return out


def fetch(a):
    """본토 코드 -> [[갈래, 보고기간, 줄 이름, 매출, 원가, 매출총이익, 회사 매출]…]"""
    sec, out = a + (".SH" if a[0] in "69" else ".SZ"), []
    for pg in range(1, 12):
        q = urllib.parse.urlencode({
            "reportName": "RPT_F10_FN_MAINOP", "filter": f'(SECUCODE="{sec}")', "pageNumber": pg, "pageSize": 200, "sortColumns": "REPORT_DATE", "sortTypes": -1, "source": "HSF10", "client": "PC",
            "columns": "MAINOP_TYPE,REPORT_DATE,ITEM_NAME,MAIN_BUSINESS_INCOME,MAIN_BUSINESS_COST,MAIN_BUSINESS_RPOFIT,TOTAL_BUSINESS_INCOME"})
        with urllib.request.urlopen(urllib.request.Request(API + q, headers=UA), timeout=20) as r:
            x = json.loads(r.read()).get("result") or {}
        out += [[str(d["MAINOP_TYPE"]), d["REPORT_DATE"][:10], d["ITEM_NAME"], d["MAIN_BUSINESS_INCOME"], d["MAIN_BUSINESS_COST"], d["MAIN_BUSINESS_RPOFIT"], d["TOTAL_BUSINESS_INCOME"]]
                for d in x.get("data") or [] if d["REPORT_DATE"] >= "2017-06"]
        if pg >= (x.get("pages") or 1):
            break
    return out


def main():
    pairs = json.loads((HERE / "data" / "ah_pairs.json").read_text(encoding="utf-8"))["pairs"]
    old = json.loads(OUT.read_text(encoding="utf-8"))["stocks"] if OUT.exists() else {}
    t0, ok, bad = time.time(), 0, []
    for k in sorted(MAP, key=lambda k: (old.get(k) or {}).get("ts", 0)):
        if time.time() - t0 > SECS or k not in pairs:
            continue
        try:
            rows = [r for r in fetch(pairs[k]) if r[0] == str(MAP[k][0]) and r[1][5:] in ("06-30", "12-31")]
        except Exception as e:                                                             # noqa: BLE001 — 한 곳이 막혀도 나머지는 받는다
            bad.append(f"{k} {str(e)[:60]}")
            continue
        was = (old.get(k) or {}).get("rows") or []
        if len({r[1] for r in rows}) < len({r[1] for r in was}):                           # 옛 기간이 사라진 답은 안 믿는다
            bad.append(f"{k} 기간이 줄었다")
            continue
        old[k] = {"a": pairs[k], "ts": int(time.time()), "rows": rows}
        ok += 1
    if not ok:
        sys.exit("!!!!! 본토 제품별 매출·원가를 하나도 못 받았다 — 파일을 안 쓴다")
    got = records(old)
    OUT.write_text(json.dumps({"source": "동방재부 F10 主营构成(본토 정기보고서 主营业务分产品)", "stocks": dict(sorted(old.items()))}, ensure_ascii=False, separators=(",", ":")).replace('"hk:', '\n"hk:'), encoding="utf-8")
    print(f"본토 제품별 이익: 받음 {ok} · 못 받음 {len(bad)} {bad[:5]} · 그림 재료 {len(got)}곳 {sum(len(r['pts']) for r in got.values())}반기")


if __name__ == "__main__":
    main()
