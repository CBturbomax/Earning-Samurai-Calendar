# -*- coding: utf-8 -*-
"""일본 사업부별 이익 -> RAW (12/24 회원님: "사업부별 OP 랑 OPM 도 별도로 해줘").

부르는 법:  segop_jp.records()            파일만 읽어 돈다
            segop_jp.records(build.FIN)   회사 전체 실적을 넘기면 검산이 촘촘해진다(권장)
돌려주는 꼴: {"jp:6758": {"names", "b", "cur", "pts": [[종료일, 3, [매출…], [이익…]]…], "marks": [[종료일, 글]…]}} — 원 단위, 없으면 None.
names 는 회사가 쓴 일본어 이름이다(EDINET 표기 먼저 = 매출 그림이 쓰는 이름). 한글은 부르는 쪽이 build.seg_ko 로 옮긴다.

재료 셋:
  E  data/segments_jp_hist.json   EDINET DB — FY2018~, 분기 누계와 연간. 매출 그림이 쓰는 그 자료의 이익 칸.
  T  data/segop_jp.json           2025-04~2026-12 결산단신 부문 표(JPX 보관소에서 한 번 받은 뒤채움 — 아무 워크플로도 안 쓴다).
  L  data/segments_jp.json "op"   오늘부터의 결산단신. scrape_fin_jp.py 가 매출과 같은 zip 에서 같이 읽어 담는다.

누계를 석 달로 푸는 셈은 매출(build.jp_hist_quarters)과 같은 길이다 — 앞 누계를 빼고, 4분기 = 연간 − 9개월. 이익이라서 다른 것 셋:
  * **음수·감소가 정상**이다. "누계는 늘기만 한다"·"연간 > 9개월" 같은 매출의 잣대로 이름을 잇거나 버리지 않는다.
  * **같은 판끼리만 뺀다.** 다음 해 공시의 전년 칸은 사업부를 다시 나눈 뒤의 값이라, 그해 공시의 올해 칸과 섞어 빼면
    합은 맞는데 사업부 하나하나가 틀린다(합 검산이 못 잡는다). 한 해는 올해 칸끼리(A) 아니면 다음 해 공시의 전년 칸끼리(B) 푼다.
  * **반쪽은 버린다.** 한 사업부라도 앞 누계를 못 찾으면 그 분기는 통째로 비운다 — 누적 막대가 사업부 하나 빠진 채 서면 거짓말이다.
검산(clean): 매출 합이 회사 총매출과 10% 넘게 어긋난 칸 · 이익 합과 회사 이익의 차이(본사 비용)가 다른 분기와 동떨어진 칸 ·
이익률이 말이 안 되는 칸 · 0 만 든 칸을 뺀다.
"""
import calendar
import itertools
import json
import re
import unicodedata
from collections import Counter
from datetime import date, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from math import exp, log
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
FROM = "2018-01-01"                # 화면은 1Q18 부터
MIN_Q = 4                          # 이보다 짧으면 그림이 안 된다
LEAK = (.0125, .20)                # 판을 못 맞춰 본 4분기를 비우는 문턱(매출·이익). 원문으로 확인한 해에 대 보고 골랐다
SLIP = .10                         # 같은 4분기를 본사 비용이 동떨어졌는가로 한 번 더 거른다(slip)
# 합계·조정 줄 — 사업부가 아니다. 이름이 비슷한 진짜 사업부(総合…·法人…·Total Pack…)를 지우지 않게 통째로 맞춘다
NOT_SEG = re.compile(
    r"^(合計|計|小計|総計|.{0,12}(報告)?セグメント(合)?計|.*(調整額?|修正消去|消去額?|全社費用|全社|本社費用?|未配分.*|配賦不能.*)|"
    r"全社[・/及びおよび]*消去.*|消去[・/及びおよび又は]*全社.*|連結（.*|(IFRS|その他の?)調整.*)$|"
    r"Eliminat|Reconcil|Unallocated|^Adjustments?\b|Adjustment(s| Amount)? Member$|^Corporate( Expenses?.*| And Elim.*|)$|"
    r"^(Reportable Segments?( Total)?|Total|(Group|Entity) Total.*|Total Of .*|Consolidated Before .*)( Member)?$|Other And Adjust|"
    r"Discontinued|非継続|へ振替|^Adj[a-z]* ?SGA", re.I)
GENERIC = re.compile(r"\b(reportable|segments?|business(es)?|related|member|division|and|the|of|group|operations?)\b", re.I)


# 화면(build.py seg_label·translit)이 한글로 못 옮기는 이름 — 이름 하나 때문에 그 분기가 통째로 빠진다. 뜻이 뚜렷한 것만 적는다
KO = {
    "千本松牧場": "센본마쓰 목장", "事業本部": "사업본부", "情報・通信分野": "정보·통신 분야", "環境保全分野": "환경 보전 분야", "エネルギー分野": "에너지 분야",
    "無機": "무기 소재", "再エネシステム販売事業": "재생에너지 시스템 판매", "地熱発電所事業": "지열발전소", "環境建材事業": "환경 건재",
    "生活・エコシステム": "생활·에코시스템", "高機能材料": "고기능 재료", "日立ハイテク": "히타치하이테크", "電子装置・システム": "전자장치·시스템",
    "生産流通事業": "생산·유통", "AISHプラットフォーム": "AISH 플랫폼", "フィナンシャル・アドバイザリー事業": "파이낸셜 어드바이저리",
    "コミュニケーションソフトウェア関連事業": "커뮤니케이션 소프트웨어", "資源事業": "자원 사업", "モバイルコミュニケーション": "모바일 커뮤니케이션",
    "モバイル・コミュニケーション": "모바일 커뮤니케이션", "The Specialty Drug Contract Distribution Business": "스페셜티 의약품 위탁유통",
    "Fire Alarm Systems": "화재경보 시스템", "Fire Extinguishing Systems": "소화 시스템", "Security Systems": "방범 시스템",
    "System Solution Reportable Segment Member": "시스템 솔루션", "ASPFood Standards Database": "ASP 규격서 데이터베이스",
    "Labor Saving Machinery And Plastic Injection Molds": "성력화 기계·금형", "CVCRelated": "CVC", "Store Real Estate Business": "점포 부동산",
    "製造領域": "제조 영역", "リードジェン事業": "리드젠", "七輪房業態": "시치린보", "生活者向けサービス事業": "생활자 서비스", "マンション事業等": "맨션",
    "小売・専門店業": "소매·전문점", "次世代モビリティ事業": "차세대 모빌리티", "岩井コスモホールディングス株式会社": "이와이코스모홀딩스", "岩井コスモ証券株式会社": "이와이코스모증권", "AIService": "AI 서비스", "BPOBusiness": "BPO", "Creator And Athlete Business": "크리에이터·애슬리트", "Crypto Assets": "가상자산",
    "ソフトバンク・ビジョン・ファンド事業": "소프트뱅크 비전펀드", "ソフトバンク・ビジョン・ファンドおよびデルタ・ファンド事業": "소프트뱅크 비전펀드·델타펀드", "社会基盤": "사회 기반", "非エネルギー事業": "비에너지",
    "コネクティッドソリューションズ": "커넥티드 솔루션즈", "コミュニケーションシステム事業": "커뮤니케이션 시스템", "日本電産モーターズ　アンド　アクチュエーターズ": "니혼덴산 모터스&액추에이터",
    "イメージング・プロダクツ＆ソリューション": "이미징 프로덕츠&솔루션", "ホームエンタテインメント＆サウンド": "홈 엔터테인먼트&사운드", "ヴィレッジヴァンガード": "빌리지뱅가드", "国内農事業": "국내 농업",
    "三井住友海上あいおい生命": "미쓰이스미토모해상 아이오이생명", "三井住友海上プライマリー生命": "미쓰이스미토모해상 프라이머리생명", "三井ダイレクト損保": "미쓰이다이렉트손보",
    "XR事業（VR、AR、MR等）": "XR(VR·AR·MR)", "輸入販売事業": "수입 판매", "溶射加工(単体)": "용사 가공(별도)", "セキュリティ機器関連事業": "보안기기", "製造装置事業": "제조장치", "仮想通貨関連事業": "가상자산",
    "スーパーマーケット関連事業": "슈퍼마켓", "遺伝子組換えカイコ開発事業": "유전자재조합 누에 개발", "ＡＳＰ規格書事業": "ASP 규격서", "ビジネスアプリケーション関連事業": "비즈니스 애플리케이션",
    "コネクティビティ＆セキュリティ": "커넥티비티·보안", "PCコンテンツ配信事業": "PC 콘텐츠 제공", "高級飲食": "고급 외식", "不動産＆フィナンシャル": "부동산·파이낸셜", "水産・機能食品事業": "수산·기능식품",
    "配電盤関連製造事業": "배전반 제조", "海外法人事業": "해외법인", "機械製作事業": "기계 제작", "コンシューマサービス事業": "컨슈머 서비스", "組込みソフトウェア事業": "임베디드 소프트웨어",
    "車両分解・計測事業": "차량 분해·계측", "車両・部品調達代行事業": "차량·부품 조달 대행", "医療用・研究用機器事業": "의료용·연구용 기기", "民間関連事業": "민간", "ベンチャーキャピタル事業": "벤처캐피털",
    "照明器具事業": "조명기구", "ヒューマンインフラ事業": "휴먼 인프라", "鉄構陸機": "철구·육상기계", "持株会社投資事業": "지주회사 투자", "あいおいニッセイ同和損保": "아이오이닛세이도와손보",
    "飲食・物販事業": "외식·물판", "三井住友海上": "미쓰이스미토모해상", "ゲーム・コミック": "게임·코믹", "ココト事業": "코코토", "海外保険子会社": "해외 보험 자회사"}

# 일본어 낱말 = 같은 뜻의 영어 낱말. 하나는 일본어, 하나는 영어 이름뿐인 줄을 크기로 이을 때 딴 뜻이면 막는다(FCC 四輪事業 ↔ Motorcycle Business)
SENSE = [tuple(re.compile(x, re.I) for x in w.split(" = ")) for w in """
四輪|自動車|車両 = auto|four.?wheel|vehic|\\bcars?\\b|mobil / 二輪 = motorcycle|two.?wheel|bike / 国内|日本 = domestic|japan / 海外|国際 = overseas|foreign|internat|global
北米|米国|アメリカ|米州|北中米 = americas?\\b|united states|\\bu\\.?s\\.?a?\\b / 欧州|ヨーロッパ|英国|ドイツ = europe|emea|\\buk\\b|german / 中国|中華 = chin(a|ese) / アジア|アセアン|ASEAN|豪亜 = asia|asean
台湾 = taiwan / 韓国 = korea / 不動産|住宅|戸建|マンション|建設|建築|土木|工事 = estate|propert|land|hous|home|resid|condo|construct|civil|build|architect|engineer|develop|public ?works
賃貸|リース|レンタル = leas|rent|propert|estate|sublet / 医療|メディカル|ヘルスケア|薬 = medic|health|pharm|drug|clinic|obstet / 食|フーズ|フード|レストラン = food|meal|eat|restaur|dining / 化学|化成|ケミカル|薬品 = chemi|pharm
電子|エレクトロ|半導体 = electr|semicon|device|digital / 機械|機器|装置|設備 = machin|equip|instrument|device|apparat|system|facilit|plant|product|tool / 物流|運送|運輸|倉庫|ロジ = logist|transport|warehous|distribut|deliver|moving|freight
教育|学習|塾|スクール = educat|school|learn|train|cram / 人材|派遣|採用|スタッフ = staff|human|person|recruit|employ|dispatch|\\bhr|resource|talent|career / 金融|ファイナンス|保険|証券 = financ|insur|securit|bank|credit|fund
広告|プロモ|マーケティング = advert|promot|market|\\bad\\b|media / ゴルフ = golf / ホテル|旅館|宿泊 = hotel|inn|accommod|lodg|resort|vacation / 小売|店舗|リテール = retail|store|shop / 介護|福祉 = nurs|care|welfare / 保育 = child|nurs
エネルギー|電力|ガス|発電 = energ|power|gas|electric|solar|fuel / 環境|リサイクル = environ|recycl|\\beco / ゲーム = game / 出版|書籍 = publi|book / 繊維|アパレル|衣料 = textil|fib|apparel|cloth|fashion / 印刷 = print
鉄鋼|鋼 = steel|iron|metal / 農 = agri|farm / 船|海運|海洋 = ship|marin|vessel|ocean|maritime|bulk / 航空 = avia|\\bair|aero / ペット = pet / 投資 = invest|capital|fund / 観光|旅行|トラベル = touris|travel / 警備|セキュリティ = secur
""".replace("\n", " / ").strip(" /").split(" / ")]


# ── 이름 ────────────────────────────────────────────────────────────
@lru_cache(maxsize=None)
def nja(s):
    """일본어 이름 열쇠. 事業·セグメント 꼬리와 기호를 뗀다."""
    s = unicodedata.normalize("NFKC", s or "").replace("&", "").replace("仮想通貨", "暗号資産").lower()
    s = re.sub(r"[\s・･、，,.&＆/／()（）\-ー－‐「」『』及びおよび]", "", s)
    return re.sub(r"(関連)?(事業|セグメント|部門|分野|ビジネス)+$", "", s) or s


@lru_cache(maxsize=None)
def nen(s):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s or "")
    s = GENERIC.sub(" ", re.sub(r"[^A-Za-z0-9 ]+", " ", s))
    return "".join(dict.fromkeys(s.lower().split()))       # 「OTC Business OTC Business」(코카콜라보틀러스) = 「OTC Business」


def is_ja(s):
    return bool(re.search(r"[぀-ヿ㐀-鿿]", s or ""))


OTHER = re.compile(r"^(その他.*|other.*|allother.*)$", re.I)


@lru_cache(maxsize=None)
def ratio(x, y):
    return 1.0 if x == y else SequenceMatcher(None, x, y).ratio()


def alike(a, b):
    """이름 둘(일본어, 영어)이 얼마나 닮았나 0~1."""
    if any(OTHER.match(x or "") for x in a) and any(OTHER.match(x or "") for x in b):
        return 1.0                                         # その他 ↔ Other
    out = 0.0
    for f, i in ((nja, 0), (nen, 1)):
        x, y = f(a[i]) if a[i] else "", f(b[i]) if b[i] else ""
        if x and y:
            out = max(out, ratio(x, y))
    return out


def like(xs, ys):
    """이름 묶음 둘이 얼마나 닮았나 0~1. 한쪽은 일본어, 한쪽은 영어뿐이라 견줄 수 없으면 None, 견줄 수 없는데 아는 낱말의 뜻이 하나도 안 겹치면 -1."""
    if any(a[i] and b[i] for a in xs for b in ys for i in (0, 1)) or any(OTHER.match(n or "") for a in xs | ys for n in a):
        return max(alike(a, b) for a in xs for b in ys)
    mean = [{k for k, w in enumerate(SENSE) for i in (0, 1) if any(w[i].search(a[i] or "") for a in ns)} for ns in (xs, ys)]
    return -1 if mean[0] and mean[1] and not mean[0] & mean[1] else None


def shaken(x, y, root):
    """앞 누계 x 와 뒤 누계 y 의 매출 몫이 통틀어 얼마나 옮겨 갔나 0~1(root = 이은 뒤의 번호). 이름만 바뀐 것이면 거의 0 이다."""
    part = []
    for t in (x, y):
        all_, box = sum(v[0] or 0 for v in t.values()) or 1, Counter()
        for k, v in t.items():
            box[root(k)] += (v[0] or 0) / all_
        part.append(box)
    return sum(abs(part[0][k] - part[1][k]) for k in set(part[0]) | set(part[1])) / 2


def believable(s, move, half):
    """크기로 고른 짝을 믿어도 되나. s = like(이름) · move = shaken(몫이 옮겨 간 정도) · half = 같은 해 안(9개월 → 연간)인가.

    이름이 안 닮았는데 다른 사업부의 몫까지 흔들렸으면 이름을 바꾼 것이 아니라 다시 나눈 것이다 — 다이와하우스 住宅ストック → 環境エネルギー,
    알프스알파인 物流 → センサー・コミュニケーション, 일본전기 パブリック → 社会基盤 이 크기가 비슷하다는 까닭으로 한 줄이 되어 있었다."""
    return s is None or s >= .55 or s >= 0 and move < (.06 if half else .10)


def apart(x, i, y, j, on=(0, 1)):
    """누계표 x 의 사업부 i 와 y 의 사업부 j 가 매출 몫(0)·이익 몫(1)에서 얼마나 떨어져 있나."""
    return sum(abs((x[i][z] or 0) / (sum(abs(v[z] or 0) for v in x.values()) or 1) - (y[j][z] or 0) / (sum(abs(v[z] or 0) for v in y.values()) or 1)) for z in on)


def kindred(xs, ys, prev, cur, lost, new):
    """닮기만 한 이름(0.95 미만) 둘을 한 사업부로 볼 만한가. xs·ys = 그 사업부가 쓴 이름들, prev·cur = 앞 표·뒤 표, lost·new = 두 표에서 짝을 못 찾은 이름.

    (ㄱ) 서로가 **또렷하게** 가장 닮았다 — 후지쓰는 부문이 다 「…ソリューション」 이라 テクノロジー 와 サービス 가 0.60 닮았지만 ハードウェア 와도 그만큼 닮았다.
    (ㄴ) 함께 갈린 다른 이름이 거의 없거나, 크기가 비슷하면서 갈린 수가 앞뒤로 같다(또는 아주 또렷하게 닮았다 — 닛폰산소 欧州ガス事業 → 欧州) — 부문을 통째로 다시 나눈 해에는 이름이 닮아도 속이 다르다(히타치 モビリティ → グリーンエナジー&モビリティ)."""
    s = max(alike(x, y) for x in xs for y in ys)
    rival = max([alike(x, n) for n in cur if n not in ys for x in xs] + [alike(n, y) for n in prev if n not in xs for y in ys], default=0)
    if s <= rival + .08:
        return False
    i, j = next((n for n in xs if n in lost), None), next((n for n in ys if n in new), None)
    if i and j and 1 < len(lost) == len(new) <= 5:          # 여럿이 한꺼번에 이름을 바꿨고 크기와 이익이 딴 짝을 가리킨다(나가세 電子 → 電子・エネルギー, 自動車・エネルギー → モビリティ 인데 이름은 거꾸로 닮았다)
        far = sorted((sum(apart(prev, x, cur, y) for x, y in zip(lost, p)), (i, j) in zip(lost, p)) for p in itertools.permutations(new))
        mine = next(c for c, has in far if has)
        if far[0][0] <= .5 * mine and mine - far[0][0] >= .12 and far[0][0] <= .1 * len(lost):
            return False
    if not all(any(v[0] for v in t.values()) for t in (prev, cur)):      # 매출 칸이 빈 표(상사의 연간 줄)는 몫을 잴 수 없다 — 앞뒤 수가 같을 때만(미쓰비시상사 電力 → Energy & Power 는 셋이 하나가 됐다)
        return len(lost) == len(new)
    rest = max(share(prev, [n for n in lost if n not in xs]), share(cur, [n for n in new if n not in ys]))
    a, b = (next((t[n][0] or 0 for n in ns if n in t), 0) for ns, t in ((xs, prev), (ys, cur)))
    size = lambda t: sum(abs(v[0] or 0) for v in t.values()) or 1                             # noqa: E731
    return rest <= .10 or (len(lost) == len(new) or s > rival + .35) and a > 0 and b > 0 and .7 <= (b / size(cur)) / (a / size(prev)) <= 1.4


def keys(n):
    """이름쌍의 똑같은지 볼 열쇠들."""
    return {("j", nja(n[0]))} - {("j", "")} | {("e", nen(n[1]))} - {("e", "")} if n[0] or n[1] else set()


# ── 날짜 ────────────────────────────────────────────────────────────
def day(s):
    return date.fromisoformat(s)


def month_end(y, m):
    while m <= 0:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


def fq_end(fy, q, endmon):
    """(회계연도 = 끝나는 해, 분기, 결산월) -> 그 분기의 끝날(월말). build.jp_hist_end 와 같은 셈."""
    return month_end(fy, endmon - 3 * (4 - q))


def snap(e):
    """52·53주 결산의 끝날(8/30·3/2)을 가까운 월말로 — 두 재료를 한 줄에 세우는 열쇠."""
    d = day(e)
    a, b = day(month_end(d.year, d.month)), day(month_end(d.year, d.month - 1))
    return (a if (a - d).days <= (d - b).days else b).isoformat()


def months(st, en):
    d = (day(en) - day(st)).days + 1
    return next((m for m, lo, hi in ((3, 80, 100), (6, 170, 195), (9, 260, 285), (12, 350, 380)) if lo <= d <= hi), 0)


# ── 누계 빼기 ───────────────────────────────────────────────────────
def share(tab, ids):
    """그 사업부들이 표에서 차지하는 몫(매출·이익 가운데 큰 쪽)."""
    out = 0
    for i in (0, 1):
        s = sum(abs(v[i] or 0) for v in tab.values())
        out = max(out, sum(abs(tab[k][i] or 0) for k in ids if k in tab) / s if s else 0)
    return out


def renamed(x, y, small, big, who):
    """앞 누계에만 있는 x 와 뒤 누계에만 있는 y 가 이름만 바뀐 한 사업부인가. who(열쇠) -> (일본어, 영어) 이름.

    서로 하나씩 짝을 잃었다고 다 한 사업부는 아니다(UT그룹 「その他」 800만 엔이 빠지고 「Solution Business」 82억 엔이 새로 섰다 · 넥스톤 캐스팅 → DD) —
    잘못 이으면 새 사업부의 반년치·한 해치가 한 분기로 선다. 이름이 또렷이 닮지 않았으면 **그 줄의 누계가 나머지 사업부와 비슷한 배수로 늘었을 때만** 잇는다."""
    a, b = who(x), who(y)
    if any(OTHER.match(n or "") for n in a) != any(OTHER.match(n or "") for n in b):
        return False
    s = like({a}, {b})
    if s == -1:
        return False
    s = 1.0 if s is None else s                             # 하나는 일본어, 하나는 영어 이름뿐이면 견줄 수 없다
    lo, hi = (.5, 3.0) if s >= .75 else (.6, 1.6) if s >= .55 else (.7, 1.4)
    u, v = small[x], big[y]
    if tuple(u) == tuple(v):                                # 그 석 달에 아무것도 없었다(코프마 Aaa → 車両分解・計測)
        return True
    if (v[0] or 0) < .85 * (u[0] or 0):                     # 누계는 줄지 않는다
        return False
    i = 0 if u[0] and v[0] and abs(u[0]) * 5 >= abs(u[1] or 0) else 1
    if not u[i] or not v[i]:
        return s >= .75
    rest = [sum(z[0] or 0 for k, z in t.items() if k != own) for t, own in ((small, x), (big, y))]
    usual = rest[1] / rest[0] if rest[0] > .1 * (u[0] or 0) and rest[1] > 0 else 1.6           # 나머지가 거의 없으면 1분기→상반기(2배)와 9개월→연간(1.33배) 사이
    return lo <= v[i] / u[i] / usual <= hi


def cut(big, small, who=lambda k: (str(k), "")):
    """누계 표 둘 -> 그 사이 석 달. 짝을 못 찾은 사업부가 3% 를 넘으면 None(반쪽 막대를 세우지 않는다)."""
    lost, new = [k for k in small if k not in big], [k for k in big if k not in small]
    if len(lost) == 1 and len(new) == 1 and renamed(lost[0], new[0], small, big, who):
        small = dict(small)
        small[new[0]] = small.pop(lost[0])
        lost, new = [], []
    if share(big, new) > .03 or share(small, lost) > .03:
        return None
    out = {}
    for k, (r, o) in big.items():
        r0, o0 = small.get(k, (None, None))
        out[k] = (None if r is None or r0 is None and (k in small or lost) else r - (r0 or 0),       # 사라진 줄이 따로 있으면 새 줄의 누계가 석 달 치인지 모른다
                  None if o is None or o0 is None else o - o0)
    # 이익 칸이 한쪽에만 있던 사업부 — 몫이 크면 그 분기를 버린다
    if share(big, [k for k in big if big[k][1] is not None and out[k][1] is None]) > .03:
        return None
    return out


def quarters_of(cum, **kw):
    """{달 수: 누계 표} + {"q": {달 수: 석 달 단독 표}} -> {분기 번호: 표}"""
    out = {}
    for q in (1, 2, 3, 4):
        one = (cum.get("q") or {}).get(3 * q)
        if one:
            out[q] = one
        elif q == 1 and 3 in cum:
            out[1] = cum[3]
        elif 3 * q in cum and 3 * (q - 1) in cum:
            gone, new = (cum.get("x") or {}).get(3 * q) or ((), ())           # 그사이 팔았거나 새로 산 사업부
            t = cut(cum[3 * q], {**{k: v for k, v in cum[3 * (q - 1)].items() if k not in gone}, **{k: (0, 0) for k in new}}, **kw)
            if t:
                out[q] = t
    if 1 not in out and 6 in cum and 2 in out:             # 상반기 누계 − 2분기 단독 = 1분기(소니처럼 석 달 칸을 같이 싣는 회사)
        t = cut(cum[6], out[2], **kw)
        if t:
            out[1] = t
    return out


def still(new, old):
    """한 해 전 같은 누계를 새 공시가 옛 공시와 같게 적었나(새 공시에서 사라진 사업부는 빼고). 그러면 그사이 사라지거나 생긴 사업부는
    팔았거나(레조낙 크라사스 · 스시로 교타루) 새로 산 것이고(모스버거 BYO), 나머지는 그대로 빼도 된다."""
    new = {k: v for k, v in new.items() if v[0] or v[1]}
    if len(new) < 2 or any(k not in old for k in new):
        return False
    return all(sum(abs((new[k][i] or 0) - (old[k][i] or 0)) for k in new) <= room * sum(abs(old[k][i] or 0) for k in new) for i, room in ((0, .005), (1, .02)))


# ── E: EDINET DB 이력 ───────────────────────────────────────────────
def edinet(rec, ann=None, old=None, tops=False):
    """-> ({회계연도: {분기: {사업부: (매출, 이익)}}}, {사업부: (일본어, 영어)}, {(회계연도, 분기): {사업부: 누계}},
           {(회계연도, 분기): 판}, {(회계연도, 분기): 판이 엇갈린 채 뺀 석 달}, {사업부: 그동안 쓴 이름쌍들})

    **연간 줄(rows)과 분기 줄(q)은 판이 다르다**(12/24 옛 결산단신 글과 견줌). 분기 줄은 그해 보고서의 올해 칸인데 연간 줄은 열에 아홉이
    **다음 해 유가증권보고서의 전년 칸**이다 — 사업부를 다시 나눈 해(대형주 넷 중 하나)는 연간 − 9개월이 두 기준을 섞은 숫자가 된다.
    총합은 맞아서 검산이 못 잡는다. 그래서 그해 결산단신 원문과 맞춰 본 결과(ann)를 받아 그 해의 4분기만 만든다:
      ann[해] = 1        연간 줄이 그해 결산단신과 같은 숫자다 -> 그대로 뺀다
      ann[해] = {이름: [매출, 이익]}  다르다 -> 그해 결산단신의 연간 값을 대신 쓴다
      ann[해] = 0        다른데 원문에서 못 읽었다 -> 4분기를 비운다
    분기 줄 가운데 TANSHIN(결산단신에서 온 2024-06 뒤 분기)도 이듬해 같은 분기 공시가 나오면 그 전년 칸으로 덮인다. 그 사이에 낀 반기보고서
    줄(160)은 올해 칸 그대로라, 2분기·3분기가 엇갈린다. 엇갈린 분기는 risk 로 돌려준다 — 부르는 쪽이 leak 로 재 보고 비운다.
    old = {"해-분기": {이름: [매출, 이익]}} 는 옛 결산단신 글에서 읽은 누계표다. 이력이 이익을 못 담은 회사(경상이익·순이익을 부문 이익으로 쓰는
    곳)와 회사 고유 부문이 빠진 분기를 통째로 갈아 끼운다. "x" 가 있으면 이력의 이익은 딴 이익이라 안 쓴다. "b" 는 이익 종류,
    "m" 은 결산월, "was" = {"2025": 3} 은 그해까지 쓰던 옛 결산월, "t" 는 점선 {"해-분기": 글} — 미국 회계기준이라 두 재료 다 없는 회사(고마쓰·캐논)는 이것뿐이다.
    tops = 작은 계(아래 부문들의 합)가 부문처럼 섞인 회사 — 그 줄을 뺀다(부르는 쪽이 매출 합이 회사 매출보다 훨씬 클 때만 켠다).

    이름 묶기는 build.jp_hist_merge·jp_hist_link 와 같은 생각이다 — 같은 분기에 함께 나온 두 이름은 딴 사업부,
    한 번도 같이 안 나오고 이름이 닮았으면 같은 사업부. 대표 이름은 가장 최근 일본어 표기."""
    cells, late, wore = {}, set(), {}                      # (fy, q) -> [(일본어, 영어, 매출, 이익)] · {((fy, q), 적힌 이름): 이름쌍}
    for fy, q, ja, en, rev, op, dt, _vb in rec.get("q") or []:
        if NOT_SEG.search(ja or "") or NOT_SEG.search(en or ""):
            continue
        box = cells.setdefault((int(fy), int(q)), {})
        if dt == "TANSHIN":
            late.add((int(fy), int(q)))
        ja, en = (ja or "").strip(), (en or "").strip()
        k, raw = (ja, en), ja
        ja = ja if is_ja(ja) else unicodedata.normalize("NFKC", ja)        # 이온 「ＧＭＳ」 = 「GMS」
        if ja and not is_ja(ja) and not en:
            k = ("", ja)
        elif ja == en or (ja and not is_ja(ja)):
            k = ("", en or ja)
        twin = box.get(k)
        if twin and (twin[1] is not None or op is None):
            continue                                       # 같은 이름이 두 번 온 줄 — 이익이 든 첫 줄
        box[k] = (rev, op)
        wore[((int(fy), int(q)), raw)] = k
    same = {}
    for r in rec.get("rows") or []:
        same.setdefault((int(r[0]), (r[1] or "").strip()), set()).add(tuple(r[2:4]))
    dup = {t for t, vs in same.items() if len(vs) > 1}
    for fy, ja, rev, op in rec.get("rows") or []:
        ja = (ja or "").strip()
        if NOT_SEG.search(ja) or (int(fy), ja) in dup:      # 연간 줄에는 영어 이름이 없어 「日本」 둘(계측·의료)을 가를 수 없다(에이앤드디·미우라공업) — 값으로 잇는 눈까지 속인다
            continue
        k = (ja, "") if is_ja(ja) else ("", unicodedata.normalize("NFKC", ja))
        cells.setdefault((int(fy), 4), {})[k] = (rev, op)
        wore[((int(fy), 4), ja)] = k
    for (fy, q), box in sorted(cells.items()):              # 매출이 이익 칸에 들어앉은 표(세키추 FY2023~ 홈센터 「이익」 76억 엔) — 한 해 앞 같은 누계의 매출만 하면 매출이다
        if not any(v[0] for v in box.values()):
            was = [(abs(v[1]), cells[(y, q)][k]) for k, v in box.items() if v[1] for y in (fy - 1, fy - 2, fy - 3, fy - 4) if (y, q) in cells and (cells[(y, q)].get(k) or (0,))[0]]
            if was and max(o / abs(b[0]) for o, b in was) > .5 and all(abs(b[1] or 0) < .5 * abs(b[0]) for o, b in was if o > .5 * abs(b[0])):
                box.update({k: (v[1], None) for k, v in box.items()})
    old = dict(old or {})
    for x in ("b", "m", "was", "t"):
        old.pop(x, None)
    if old.pop("x", None):
        cells = {t: {k: (v[0], None) for k, v in box.items()} for t, box in cells.items()}
    for t, box in old.items():
        t = tuple(int(x) for x in t.split("-"))
        if not box:                                         # 0 = 그 누계는 못 쓴다 — 3분기에 사업부를 다시 나눠 앞 누계와 기준이 다르다(나가세 3Q24)
            cells.pop(t, None)
            continue
        cells[t] = {(n, "") if is_ja(n) else ("", unicodedata.normalize("NFKC", n)): tuple(v) for n, v in box.items()}
        late.discard(t)
    first = min((fy for fy, q in cells if q < 4), default=0)
    seen_ = {x for (fy, _q), box in cells.items() if fy >= first for k in box for x in k if x}
    for t in [t for t in cells if t[0] < first]:            # 분기 누계가 없는 옛 해의 연간 줄에만 있는 이름 — 분기를 못 만들면서 남의 이름이 된다(도리돌: 2018년 「とりどーる」 가 카페의 이름이 됐다)
        cells[t] = {k: v for k, v in cells[t].items() if k[0] in seen_ or k[1] in seen_}
    if not cells:
        return {}, {}, {}, {}, set(), {}, set()
    # 같은 이름끼리 먼저(일본어가 같거나 영어가 같으면), 그다음 닮은 이름 — 시간 차례로 이어 간다
    clusters, where = [], {}                               # {"n": {이름쌍}, "k": 열쇠, "at": [(fy,q)…], "last": 이름쌍}
    for t in sorted(cells):
        left, used = list(cells[t]), set()

        def attach(k, c):
            c["n"].add(k)
            c["k"] |= keys(k)
            c["at"].append(t)
            c["last"] = k
            where[(t, k)] = c
            used.add(id(c))
        same = [(c["last"] == k, bool(k[0]) and any(n[0] == k[0] for n in c["n"]), c["at"][-1], k, c) for k in left for c in clusters if c["k"] & keys(k)]
        for _l, _j, _m, k, c in sorted(same, key=lambda p: (-p[0], -p[1], [-x for x in p[2]], p[3])):      # 일본어가 같은 쪽 먼저 — 建設事業 과 建設関連事業 은 영어가 둘 다 「Construction」 이다
            if k in left and id(c) not in used:
                attach(k, c)
                left.remove(k)
        if left:
            near = [c for c in clusters if id(c) not in used and (t[0] - c["at"][-1][0]) * 4 + t[1] - c["at"][-1][1] <= 5]
            pairs = [(max(alike(k, n) for n in c["n"]), c["at"][-1], k, c) for k in left for c in near]
            gone = {c["at"][-1]: [n for n in cells[c["at"][-1]] if id(where[(c["at"][-1], n)]) not in used] for c in near}
            fresh = list(left)
            pairs = [p for p in pairs if p[0] >= .95 or p[0] >= .55 and kindred(p[3]["n"], {p[2]}, cells[p[1]], cells[t], gone[p[1]], fresh)]
            for s, _m, k, c in sorted(pairs, key=lambda p: (-p[0], [-x for x in p[1]], p[2])):
                # 닮은 이름으로 잇는 것은 바로 앞 누계보다 터무니없이 다르면 안 된다
                if s >= .55 and k in left and id(c) not in used and near_size(cells, c, t, k, s):
                    attach(k, c)
                    left.remove(k)
        for k in left:
            clusters.append({"n": set(), "k": set(), "at": [], "last": k})
            attach(k, clusters[-1])
    for c in list(clusters):                                # 닮은 이름으로 이었는데 이름이 바뀔 때마다 몫이 두 배 넘게 뛴다(크레오 クレオソリューション ↔ ソリューションサービス — 1분기만 자회사 이름) — 이름대로 다시 가른다
        wear = {t: next(k for k in cells[t] if where[(t, k)] is c) for t in c["at"]}
        part = {t: (cells[t][k][0] or 0) / (sum(v[0] or 0 for v in cells[t].values()) or 1) for t, k in wear.items()}
        jump = [abs(log(part[b] / part[a])) for a, b in zip(c["at"], c["at"][1:]) if min(part[a], part[b]) > 0 and alike(wear[a], wear[b]) < .95]
        if len(jump) >= 5 and median(jump) >= log(2):
            apart_ = {}
            for t in c["at"]:
                n = next((x for x in apart_ if alike(x, wear[t]) >= .95), wear[t])
                d = apart_.setdefault(n, {"n": set(), "k": set(), "at": [], "last": n})
                d["n"].add(wear[t])
                d["at"].append(t)
                where[(t, wear[t])] = d
            clusters[clusters.index(c):clusters.index(c) + 1] = apart_.values()
    # 같은 해 안에서 이름으로 못 이은 한 짝(연간 표만 다른 이름을 쓰는 회사) — 짝이 하나뿐이고 크기가 맞을 때만
    names, ident = {}, {}
    for i, c in enumerate(clusters):
        ja = next((n[0] for t in sorted(c["at"], reverse=True) for n in c["n"] if n[0] and where.get((t, n)) is c), "")
        en = next((n[1] for t in sorted(c["at"], reverse=True) for n in c["n"] if n[1] and where.get((t, n)) is c), "")
        ident[id(c)] = i
        names[i] = (ja, en)
    cum = {t: {ident[id(where[(t, k)])]: v for k, v in box.items()} for t, box in cells.items()}
    call = {(t, n): ident[id(where[(t, k)])] for (t, n), k in wore.items() if (t, k) in where}              # 그때 그 이름이 가리킨 사업부
    if tops:
        hit, seen = Counter(), Counter(k for box in cum.values() for k in box)
        for box in cum.values():
            hit.update(subtotals(box))
        tops_ = {k for k, n in hit.items() if n >= max(2, .5 * seen[k])}
        one_child = Counter(p for box in cum.values() for p in itertools.combinations(sorted(k for k in box if k not in tops_ and box[k][0] and box[k][1]), 2) if box[p[0]] == box[p[1]])
        for (i, j), n in one_child.items():                 # 아래가 하나뿐인 계는 값이 똑같다(에이앤드디 반도체 = 반도체 일본)
            if n >= max(2, .5 * min(seen[i], seen[j])):
                tops_.add(max((i, j), key=lambda k: (hit[k], k)))
        for k in tops_:
            for box in cum.values():
                box.pop(k, None)
    newest = max(late) if late else (0, 0)
    again = lambda fy, q: ((ann or {}).get(str(fy)) is None and (fy + 1, 4) in cum) if q == 4 else ((fy, q) in late and (fy + 1, q) <= newest)      # noqa: E731  이듬해 공시가 다시 낸 칸인가
    filed = {(fy, q): 4 * fy + q + (4 if f"{fy}-{q}" not in old and again(fy, q) else 0) for fy, q in cum}
    used = {k: max(filed[t] for t in cum if k in cum[t]) for k in {k for box in cum.values() for k in box}}
    nick = {ident[id(c)]: set(c["n"]) for c in clusters}
    real = {(int(y), 4): {f(n): v for n, v in got.items() for f in (nja, nen) if f(n)} for y, got in (ann or {}).items() if isinstance(got, dict)}         # 그해 연간 공시에서 읽은 값

    def proof(i, j, t):
        """그해 공시의 옛 이름 i 값과 이듬해 공시가 다시 낸 새 이름 j 값이 같은가 — 다르면 이름만 바꾼 것이 아니다(샤프 8Kエコシステム 5,854억 엔 ↔ スマートオフィス 5,564억 엔)."""
        a, b = next((real[t][x] for n in nick[i] for x in (nja(n[0]), nen(n[1])) if x and x in real[t]), None) if t in real else None, cum[t].get(j)
        if not a or not b or a[0] is None or b[0] is None:
            return None
        near = lambda r, o: abs(a[0] - b[0]) <= r * abs(a[0]) + 1e6 and (a[1] is None or b[1] is None or abs(a[1] - b[1]) <= o * abs(a[1]) + 1e6)      # noqa: E731
        return near(.003, .03) or (None if near(.03, .10) else False)      # 조금만 다르면 이름을 바꾸며 잔손질한 것일 수 있다(이온 ドラッグ → ヘルス＆ウエルネス 2%) — 다른 눈에 맡긴다
    for fix, ts in rotated(cum):
        for t in ts:
            cum[t] = {fix.get(k, k): v for k, v in cum[t].items()}
            call = {k: fix.get(v, v) if k[0] == t else v for k, v in call.items()}
    for _round in range(4):                                 # 이름만 바뀐 사업부 — 뒤에 나온 이름으로 모은다. 한 짝을 이으면 다음 짝이 보인다(니테라: 1분기만 두 부문을 영어로 적는다)
        pairs = handoffs(cum, filed, nick, proof)
        for x, y, since in pairs:
            for t, box in cum.items():
                if x in box and t >= since:
                    box[y] = box.pop(x)
            if any(x in box for box in cum.values()):       # 앞쪽 표에는 딴 사업부로 남는다 — 그 뒤에 쓴 이름만 넘겨준다
                used[y] = max(filed[t] for t in cum if y in cum[t])
                nick[y] |= {n for (t, n), c in where.items() if t >= since and ident[id(c)] == x}
                call = {k: y if v == x and k[0] >= since else v for k, v in call.items()}
                continue
            now, was = sorted((x, y), key=lambda k: -used[k])          # 나중에 쓴 이름이 대표다(인터액션 IoT関連事業)
            names[y] = (names[now][0] or names[was][0], names[now][1] or names[was][1])
            nick[y] |= nick[x]
            used[y] = used[now]
            call = {k: y if v == x else v for k, v in call.items()}
        if not pairs:
            break
    for fy in sorted({t[0] for t in cum}):
        for (_y, p), (_z, q) in zip(ts := [t for t in sorted(cum) if t[0] == fy], ts[1:]):
            for i, j in retagged(cum[(fy, p)], p, cum[(fy, q)], q):
                old_, now = sorted((i, j), key=lambda k: sum(k in cum[t] for t in ts) + .5 * (k == j))      # 그해에 더 자주 쓴(같으면 나중) 이름으로
                for t in ts:
                    if old_ in cum[t] and now not in cum[t]:
                        cum[t][now] = cum[t].pop(old_)
        got = crossed({3 * q: cum[(fy, q)] for q in (1, 2, 3, 4) if (fy, q) in cum})
        if got:                                             # 그해 표 하나만 이름이 뒤섞였다
            cum[(fy, got[0] // 3)] = {got[1].get(k, k): v for k, v in cum[(fy, got[0] // 3)].items()}
        a, b = cum.get((fy, 3)), cum.get((fy, 4))
        if not a or not b:
            continue
        off = [k for k in a if k in b and (a[k][0] or 0) > 0 and not .95 <= (b[k][0] or 0) / a[k][0] <= 2.5]
        if 2 <= len(off) <= 4:                              # 연간 줄만 이름이 서로 바뀐 해(유아사후나쇼쿠 2025·2026 상사 ↔ 부동산) — 바꿔 놓으면 다 맞는 길이 하나뿐일 때만
            fit = [p for p in itertools.permutations(off) if all(1.1 <= (b[y][0] or 0) / a[x][0] <= 1.7 for x, y in zip(off, p))]
            if len(fit) == 1:
                b.update({x: v for x, v in zip(off, [b[y] for y in fit[0]])})
        lost, new = [k for k in a if k not in b and (a[k][0] or 0) > 0], [k for k in b if k not in a and b[k][0]]
        fits = {k: [j for j in lost if 1.15 <= b[k][0] / a[j][0] <= 1.6] for k in new}
        near = {k: [j for j in lost if .95 <= b[k][0] / a[j][0] <= 2.2] for k in new}         # 딴 짝도 아슬아슬하게 비껴갔으면 고른 것이 아니다(닛폰신고 — 두 부문이 서로 바뀌었다)
        for k, js in fits.items():
            if len(js) == 1 and near[k] == js and sum(js[0] in x for x in near.values()) == 1 and (known := proof(js[0], k, (fy, 4))) is not False and (known or believable(like(nick[js[0]], nick[k]), shaken(a, b, lambda z: js[0] if z == k else z), True)):      # noqa: B023
                b[js[0]] = b.pop(k)
    for t, fix in mislabeled(cum, {t for t in cum if f"{t[0]}-{t[1]}" not in old and again(*t)}):
        cum[t] = {fix.get(k, k): v for k, v in cum[t].items()}
    ys, vint, shifted = {}, {}, set()
    for (fy, q), box in sorted(cum.items()):
        vint[(fy, q)] = "A"
        if f"{fy}-{q}" in old:
            pass
        elif q < 4:
            if again(fy, q):
                vint[(fy, q)] = "B"
        else:
            got = (ann or {}).get(str(fy))
            if got == 0:
                continue
            if got is None:
                if again(fy, q):
                    vint[(fy, q)] = "B"
            elif got != 1:
                by = {n: k for k, nm in names.items() for n in nm if n}
                row, box = box, {}
                for n, v in got.items():                    # 대표 이름은 나중 것이라(리크루트 「メディア＆ソリューション」 → 「マッチング＆…」) 그해에 쓰던 이름으로 찾는다
                    k = next((call[(t, n)] for t in ((fy, 3), (fy, 2), (fy, 1), (fy - 1, 4)) if (t, n) in call), by.get(n))
                    if k is not None:
                        box[k] = tuple(v)
                if len(box) < len(got):
                    continue
                if moved({4: box}, {4: row}):               # 이듬해에 다시 나눴다 — 이름이 그대로여도(제이프런트 2021년 부동산 144억 → 425억 엔) 다음 해 첫 분기에 점선
                    shifted.add(fy + 1)
        ys.setdefault(fy, {})[3 * q] = box
    out = {fy: quarters_of(c, who=names.get) for fy, c in ys.items()}
    risk = {(fy, q) for fy, qs in out.items() for q in qs if q > 1 and vint[(fy, q)] != vint.get((fy, q - 1))}
    return out, names, {(fy, m // 3): t for fy, c in ys.items() for m, t in c.items()}, vint, risk, nick, shifted


def retagged(x, p, y, q):
    """한 해의 잇단 두 누계(p 분기까지 x, q 분기까지 y)에서 이름만 바뀐 짝 -> [(앞 이름, 뒤 이름)].

    다른 해에는 두 이름이 나란히 있어 handoffs 가 못 잇는다(SWCC 는 1분기만 通信・産業用デバイス 를 「電力システム事業」 으로, 히카리통신은 取次販売 을 「保険事業」 으로 달았다).
    사라진 이름과 생긴 이름의 수가 같고 분기당 매출이 12% 안에서 하나씩 맞을 때만 — 그러면 그 해에 한해 같은 사업부다."""
    lost, new = [k for k in x if k not in y and (x[k][0] or 0) > 0], [k for k in y if k not in x and (y[k][0] or 0) > 0]
    if not lost or len(lost) != len(new) or max(share(x, lost), share(y, new)) <= .03:
        return []
    got = match({(i, j): (y[j][0] / q) / (x[i][0] / p) for i in lost for j in new}, lost, new)
    return got if len(got) == len(lost) and all(abs(log((y[j][0] / q) / (x[i][0] / p))) <= .12 for i, j in got) else []


def crossed(boxes):
    """한 해의 누계표 {달 수: {사업부: (매출, 이익)}} 가운데 **하나만 이름이 서로 바뀌어 있나** -> (달 수, {적힌 이름: 맞는 이름}) | None.

    회사가 공시마다 태그를 뒤섞어 단 것이다(야후 1분기의 미디어 ↔ 상거래, 다카라 2분기의 세 부문, 캐논MJ 2026 2분기, 가도카와). 이름대로 빼면 매출이 음수로 나온다.
    나머지 표끼리는 한 달 매출이 고르게 이어지고, 그 표 하나를 바꿔 적으면 앞뒤가 다 맞는 길이 **하나뿐일 때만** 고친다."""
    ms = sorted(m for m, t in boxes.items() if t)
    if len(ms) < 3:
        return None
    per = {m: {k: v[0] / m for k, v in boxes[m].items() if v[0] and v[0] > 0} for m in ms}
    fine = lambda x, y, hi=1.6: x and y and 1 / hi <= x / y <= hi                             # noqa: E731
    found = []
    for m in ms:
        rest = [x for x in ms if x != m]
        near = [x for x in (max((z for z in rest if z < m), default=None), min((z for z in rest if z > m), default=None)) if x]
        off = [k for k in per[m] if any(k in per[z] and not fine(per[m][k], per[z][k]) for z in near)]
        if not 2 <= len(off) <= 4 or any(k in per[a] and k in per[b] and not fine(per[a][k], per[b][k]) for k in off for a, b in zip(rest, rest[1:])):
            continue
        home = [k for k in off if all(k in per[z] for z in near)]
        if len(home) != len(off):
            continue
        fit = [p for p in itertools.permutations(off) if all(fine(per[m][x], per[z][y], 1.45) for x, y in zip(off, p) for z in near)]
        if len(fit) == 1:
            found.append((m, dict(zip(off, fit[0]))))
    return found[0] if len(found) == 1 else None


def wobble(tabs, ks):
    """한 해의 누계표들 [(분기 번호, 표)] 을 석 달씩 풀었을 때 그 사업부들이 얼마나 들쭉날쭉한가 -> (매출 몫, 이익 — 분기 매출에 견준 것) | None."""
    qs, prev = [], None
    for q, t in tabs:
        n = q - (prev[0] if prev else 0)
        sub = lambda k, i: ((t[k][i] or 0) - ((prev[1][k][i] or 0) if prev else 0)) / n      # noqa: B023,E731
        tot = (sum(v[0] or 0 for v in t.values()) - (sum(v[0] or 0 for v in prev[1].values()) if prev else 0)) / n
        if tot <= 0:
            return None
        qs.append((n, {k: (sub(k, 0) / tot, sub(k, 1)) for k in ks}, tot))
        prev = q, t
    size, out = sum(n for n, _d, _t in qs), []
    for i, unit in ((0, 1), (1, sum(n * t for n, _d, t in qs) / sum(n for n, _d, _t in qs))):
        mid = {k: sum(n * d[k][i] for n, d, _t in qs) / size for k in ks}
        out.append(sum(n * abs(d[k][i] - mid[k]) for n, d, _t in qs for k in ks) / size / unit)
    return out


def mislabeled(cum, later=()):
    """한 해 안에서 공시 하나(또는 앞쪽 잇단 공시)만 **이름표가 서로 바뀐** 것 -> [((해, 분기), {적힌 번호: 맞는 번호})]. later = 이듬해 공시가 다시 낸 칸들.

    crossed 는 크기가 1.6배 넘게 다른 것만 본다. 닛토보는 해마다 반기보고서만 機能材 ↔ 設備材 이 바뀌어 있고(2·3분기가 다 틀린다), 미쓰비시제지는 1분기·반기,
    다카라는 2022 반기(바이오 ↔ 인터내셔널), 오픈업그룹은 2023 1분기 네 부문이 돌아가며 바뀌었다 — 결산단신 글로 확인. 매출 몫과 이익은 서로 다른 잣대라서,
    바꿔 놓으면 **둘 다 함께** 고르게 될 때만 고친다(한쪽만이면 계절이다). 앞쪽 공시와 뒤쪽 공시가 맞서면 연간 쪽 이름을 믿는다.
    같은 분기가 두 해 넘게 똑같이 바뀌어 있으면 회사의 버릇이다 — 표가 셋이 안 되는 올해도 그렇게 본다(뚜렷이 나빠지지만 않으면)."""
    put = lambda t, fix: {fix.get(k, k): v for k, v in t.items()}                            # noqa: E731
    done, big = {}, lambda t: sum(v[0] or 0 for v in t.values()) or 1                        # noqa: E731
    years = {}
    for (fy, q), t in sorted(cum.items()):
        years.setdefault(fy, []).append((q, t))

    def look(tabs):
        ks = [k for k in tabs[0][1] if all(k in t and None not in t[k] for _q, t in tabs)]
        ks = sorted((k for k in ks if max((t[k][0] or 0) / big(t) for _q, t in tabs) >= .04), key=lambda k: -(tabs[-1][1][k][0] or 0))[:5]
        base, best = wobble(tabs, ks) if len(ks) > 1 else None, None
        if not base or base[0] < .05 or base[1] < .004:
            return None
        for n in (2, 3, 4):
            for sub in itertools.combinations(ks, n):
                for p in itertools.permutations(sub):
                    fix = dict(zip(sub, p))
                    for run in [(i,) for i in range(len(tabs) - 1)] + [tuple(range(n)) for n in range(2, len(tabs))] if all(x != y for x, y in fix.items()) else ():
                        got = wobble([(q, put(t, fix) if i in run else t) for i, (q, t) in enumerate(tabs)], ks)
                        if got and got[0] <= .6 * base[0] and got[1] <= .5 * base[1] and (best is None or got[0] / base[0] + got[1] / base[1] < best[0] - 1e-9):
                            best = got[0] / base[0] + got[1] / base[1], fix, [tabs[i][0] for i in run]
        return best
    for fy, tabs in years.items():
        got = look(tabs) if len(tabs) > 2 else None
        if not got and len(tabs) == 4 and (fy, 4) in later:  # 연간만 이듬해 공시(다시 나눈 기준)면 앞의 셋끼리 본다
            got = look(tabs[:3])
        for q in got[2] if got else ():
            done[(fy, q)] = got[1]
    habit = {}
    for (fy, q), fix in done.items():
        habit.setdefault(tuple(sorted(fix.items())), {}).setdefault(q, []).append(fy)
    for pairs, by in habit.items():
        fix = dict(pairs)
        by = {q: min(fys) for q, fys in by.items() if len(fys) > 1}
        for fy, tabs in years.items():
            qs = [q for q, t in tabs if q in by and fy > by[q] and (fy, q) not in done and set(fix) <= set(t)]
            if qs:
                a, b = (wobble([(q, put(t, done.get((fy, q)) or (fix if i and q in qs else {})) ) for q, t in tabs], list(fix)) if len(tabs) > 2 and all(set(fix) <= set(t) for _q, t in tabs) else None for i in (0, 1))
                if not a or b and b[0] / max(a[0], 1e-9) + b[1] / max(a[1], 1e-9) <= 2:
                    done.update({(fy, q): fix for q in qs})
    return sorted(done.items())


def straighten(docs):
    """결산단신 하나만 태그를 뒤섞어 단 회사(캐논MJ 2026 2분기) — 그 공시의 태그를 맞는 이름으로 옮긴다(올해 칸·전년 칸 함께)."""
    years = {}
    for e, d in docs.items():
        for s, row in d["s"].items():
            st, en = s.split("/")
            if snap(en) == snap(d_end(d)) and months(st, en):
                years.setdefault(st, {})[months(st, en)] = (e, row)
    fix = {}
    for st, by in years.items():
        got = crossed({m: row for m, (_e, row) in by.items()})
        if got:
            fix[by[got[0]][0]] = got[1]
    return {e: d if e not in fix else {**d, "m": {fix[e].get(n, n): ja for n, ja in d["m"].items()},
                                       "s": {s: {fix[e].get(n, n): v for n, v in row.items()} for s, row in d["s"].items()}} for e, d in docs.items()} if fix else docs


def weave(p, q):
    """두 이름이 나온 때가 서로 엇갈려 있나(가 → 나 → 가) — 사업부를 다시 나눈 것이면 옛 이름이 돌아오지 않는다."""
    return any(min(p) < t < max(p) for t in q) or any(min(q) < t < max(q) for t in p)


def match(rate, xs, ys):
    """사라진 이름 여럿과 생긴 이름 여럿을 매출 크기로 짝짓는다. **짝이 하나로 정해질 때만** — 모두가 맞는 길이 하나이거나, 그 짝만 크기가 닿을 때."""
    cost = lambda i, j: abs(log(rate[(i, j)])) if rate.get((i, j), 0) > 0 else 9.0            # noqa: E731
    if len(xs) == len(ys) <= 5:
        by = sorted(((sum(cost(i, j) for i, j in zip(xs, p)), p) for p in itertools.permutations(ys)), key=lambda x: x[0])
        if all(cost(i, j) <= .3 for i, j in zip(xs, by[0][1])) and (len(by) < 2 or by[1][0] - by[0][0] >= .3):
            return list(zip(xs, by[0][1]))
    return [(i, j) for i in xs for j in ys if cost(i, j) <= .53 and all(cost(i, z) > .92 for z in ys if z != j) and all(cost(z, j) > .92 for z in xs if z != i)]


def untangle(docs):
    """한 공시가 두 부문의 태그를 서로 바꿔 단 것(캐논MJ 2026 2분기 — 에어리어 ↔ 엔터프라이즈) — 같은 기간을 적은 다른 공시와 **값은 그대로이고 이름만 서로 바뀌어** 있다.

    crossed 는 크기가 비슷한 두 부문을 못 본다. 둘 가운데 어느 공시가 틀렸나는 같은 해 앞뒤 누계와 한 달 매출이 더 고르게 이어지는 쪽으로 가린다."""
    ytds = {}
    for e, d in docs.items():
        sp = max((s for s in d["s"] if s.endswith(d_end(d))), key=lambda s: months(*s.split("/")))
        ytds[e] = sp.split("/")[0], months(*sp.split("/")), d["s"][sp]

    def rough(e, row):
        st, m, _r = ytds[e]
        out = 0
        for x, (s2, m2, r2) in ytds.items():
            if x != e and s2 == st and m and m2 and abs(m2 - m) == 3:
                out += sum(abs(log((row[k][0] / m) / (r2[k][0] / m2))) for k in row if k in r2 and (row[k][0] or 0) > 0 and (r2[k][0] or 0) > 0)
        return out
    spans = {}
    for e, d in docs.items():
        for s, row in d["s"].items():
            spans.setdefault(s, []).append((e, row))
    for got in spans.values():
        for (e1, a), (e2, b) in itertools.combinations(got, 2):
            off = [k for k in a if k in b and a[k] != b[k]]
            if set(a) != set(b) or not 2 <= len(off) <= 3 or any(not a[k][0] for k in off):
                continue
            to = {k: [x for x in off if b[x] == a[k]] for k in off}
            if any(len(v) != 1 for v in to.values()):
                continue
            to = {k: v[0] for k, v in to.items()}          # e1 의 이름 -> e2 가 단 이름
            back = {v: k for k, v in to.items()}
            gain = {e: rough(e, ytds[e][2]) - rough(e, {fix.get(k, k): v for k, v in ytds[e][2].items()}) for e, fix in ((e1, to), (e2, back))}
            e = max(gain, key=gain.get)
            if gain[e] > .1:
                fix, d = to if e == e1 else back, docs[e]
                return {**docs, e: {**d, "m": {fix.get(n, n): ja for n, ja in d["m"].items()}, "s": {s: {fix.get(n, n): v for n, v in row.items()} for s, row in d["s"].items()}}}
    return docs


def rotated(cum):
    """해마다 어느 한 공시에서만 이름표가 **통째로 돌아가 있는** 것 -> [({적힌 번호: 맞는 번호}, [그 누계표들])].

    다카라는 반기보고서만 宝酒造 를 「宝酒造グループ」, 宝酒造インターナショナル 을 「タカラバイオ」, タカラバイオ 를 「宝ヘルスケア」 로 적는다. 양쪽에 다 있는 이름(タカラバイオ)도
    딴 사업부라서 handoffs 는 못 푼다. 앞뒤 공시가 다 다른 이름을 쓰는 표가 세 해 넘게 있을 때, 그 자리를 다 모아 매출 몫·이익 몫으로 짝짓는다(짝이 하나로 정해질 때만)."""
    ts, spots, out = sorted(cum), {}, []
    for i, t in enumerate(ts[1:-1], 1):
        x, near = set(cum[t]), [n for n in (ts[i - 1], ts[i + 1]) if abs((n[0] - t[0]) * 4 + n[1] - t[1]) <= 2]
        few = {frozenset(x - set(cum[n])) for n in near}
        many = {frozenset(set(cum[n]) - x) for n in near}
        if len(near) == 2 and len(few) == len(many) == 1 and 0 < len(*few) == len(*many):
            spots.setdefault((*few, *many), []).extend((t, n) for n in near)
    for (few, many), rows in spots.items():
        both = sorted(set.intersection(*(set(cum[t]) & set(cum[n]) for t, n in rows)))
        xs, ys = sorted(few) + both, sorted(many) + both
        if len(rows) < 6 or not both or len(xs) > 6:
            continue
        gap = {(i, j): [apart(cum[t], i, cum[n], j, on) for on in ((0, 1), (0,)) for t, n in rows] for i in xs for j in ys}
        ways = sorted((sum(median(gap[p][:len(rows)]) for p in zip(xs, q)), q) for q in itertools.permutations(ys))
        fix = dict(zip(xs, ways[0][1]))
        if ways[0][0] <= .08 * len(xs) and ways[1][0] - ways[0][0] >= .05 and any(fix[k] != k for k in both) and all(max(gap[p][len(rows):]) <= .12 for p in fix.items()):
            fits = lambda t: (n := min((n for n in ts if many <= set(cum[n])), key=lambda n: abs((n[0] - t[0]) * 4 + n[1] - t[1]))) and sum(apart(cum[t], i, cum[n], j) for i, j in fix.items()) <= .08 * len(xs)      # noqa: B023,E731
            out.append((fix, [t for t in ts if set(xs) <= set(cum[t]) and not many & set(cum[t]) and (t in dict(rows) or fits(t))]))      # 글리코 2018년은 반기·9개월이 잇달아 돌아가 있다
    return out


def handoffs(cum, filed, nick, proof=lambda i, j, t: None):
    """잇단 두 누계에서 사라진 이름과 생긴 이름의 짝, 분기당 매출이 비슷하고 같은 표에 함께 나온 적이 없는 것 -> [(옛 번호, 새 번호, 언제부터)].

    이력은 같은 사업부를 어떤 분기는 영어로, 어떤 분기는 일본어로 적는다(닛산화학 Healthcare ↔ ヘルスケア事業). 이름으로는 못 잇는다.
    여럿이 한꺼번에 바뀌었으면 (ㄱ) 옛 이름이 나중에 돌아온 것(호켄 1분기만 充填事業, 나머지는 Replenishing) (ㄴ) 나머지 사업부는 그대로인데 크기가 15% 안에서
    하나씩 맞는 것(멕 中国·香港 → SUZHOU·ZHUHAI)만 잇는다 — 그 밖에는 다시 나눈 것일 수 있다. 크기는 바뀐 자리를 **다 모은 가운데 값**으로 견준다:
    한 자리만 보면 계절 때문에 엇갈려 이어진다(인터액션은 해마다 세 벌의 이름을 돌려 쓴다).
    돌아왔는지는 **공시 차례**(filed = {(해, 분기): 공시 번호})로 본다 — 이력에는 이듬해 공시가 다시 낸 분기가 섞여 있어, 분기 차례로 보면 다시 나눈 회사도
    옛 이름이 돌아온 것 같다(삿포로 酒類 → Domestic → 酒類). nick = {번호: 쓴 이름들} — 뜻이 어긋나거나 몫이 흔들린 짝은 믿지 않는다(believable).
    proof(옛 번호, 새 번호, 때) = 그해 공시에서 읽은 값으로 아는 것(같다 · 다르다 · 모름 None)."""
    ts, at, out, to, steps, logs, same = sorted(cum), {}, [], {}, [], {}, {}
    for t in ts:
        for k in cum[t]:
            at.setdefault(k, set()).add(t)

    def root(k):
        while k in to:
            k = to[k]
        return k
    for a, b in zip(ts, ts[1:]):
        x, y = cum[a], cum[b]
        lost, new = [k for k in x if k not in y and (x[k][0] or 0) > 0], [k for k in y if k not in x and (y[k][0] or 0) > 0]
        if not lost or not new or b[0] - a[0] > 1:
            continue
        steps.append((a, b, lost, new))
        same.setdefault(frozenset((frozenset(lost), frozenset(new))), []).append((a, b, lost, new))
        for i, j in itertools.product(lost, new):
            r = log((y[j][0] / b[1]) / (x[i][0] / a[1]))
            logs.setdefault((i, j), []).append(r)
            logs.setdefault((j, i), []).append(-r)
    for spots in same.values():                             # 같은 이름 묶음끼리 여러 번 오가는 회사(닛피는 연간만 일본어, 크레오는 1분기만 자회사 이름으로 적는다) — 오간 자리를 다 모아 매출 몫과 이익 몫으로 짝짓는다
        xs, ys = spots[0][2:]
        if not 1 < len(xs) == len(ys) <= 5 or all(set(s[2]) == set(xs) for s in spots) or len(spots) < 5 and any(at[i] & at[j] for i in xs for j in ys):
            continue                                        # 함께 나온 적이 있는 이름이 섞였으면 다섯 번 넘게 오갔을 때만(글리코 — 연간만 일본어 이름)
        gap = lambda i, j, on: [apart(cum[a], i, cum[b], j, on) if i in cum[a] else apart(cum[b], i, cum[a], j, on) for a, b, _l, _n in spots]      # noqa: B023,E731
        ways = sorted((sum(median(gap(i, j, (0, 1))) for i, j in zip(xs, q)), q) for q in itertools.permutations(ys))
        if any(at[i] & at[j] for i, j in zip(xs, ways[0][1])) or ways[0][0] > .08 * len(xs) or ways[1][0] - ways[0][0] < .05 or max(max(gap(i, j, (0,))) for i, j in zip(xs, ways[0][1])) > .12:
            continue                                        # 한 자리라도 매출 몫이 12% 넘게 뛰면 딴 사업부다(밸류골프 メディカル 600만 엔 → トラベル 7억 엔)
        if any(like(nick[i], nick[j]) == -1 for i, j in zip(xs, ways[0][1])):
            continue
        a, b = (min(t for k in ks for t in at[k]) for ks in (xs, ys))
        first = next((s for s in steps if s[1] == max(a, b)), None)
        again = first and {frozenset(first[2]), frozenset(first[3])} != {frozenset(xs), frozenset(ys)} and sum(t < max(a, b) for t in set().union(*(at[k] for k in (xs if a < b else ys)))) > 1
        since = max(a, b) if again else (0, 0)
        for i, j in zip(xs, ways[0][1]) if a < b else zip(ways[0][1], xs):       # 처음 바뀐 자리가 다시 나눈 것이면(디티에스 2022년 넷 → 셋) 그 뒤 표에 남은 옛 이름표만 새 이름으로 — 그 앞은 딴 사업부다
            out.append((i, j, since))
            to[i] = j
            at[j] |= at[i]
        if since[0]:
            return out
    for a, b, lost, new in steps:
        x, y = cum[a], cum[b]
        may = [(i, j) for i in lost for j in new if root(i) != root(j) and not at[root(i)] & at[root(j)]]
        if len(lost) == len(new) == 1:
            pairs = [(i, j) for i, j in may if .6 <= (y[j][0] / b[1]) / (x[i][0] / a[1]) <= 1.7]
        else:
            rate = {p: exp(median(logs[p])) for p in may}
            pairs = [(i, j) for i, j in match(rate, lost, new) if weave(*({filed[t] for t in at[root(k)]} for k in (i, j)))
                     or len(lost) == len(new) and all(abs(log(rate[p])) <= .15 for p in match(rate, lost, new)) and max(share(x, lost), share(y, new)) <= .6]
        with_ = {i: j for i, j in pairs}
        move = shaken(x, y, lambda k: root(with_.get(k, k))) if pairs else 0                  # noqa: B023
        half, trust = a[0] == b[0] and b[1] == 4, []
        for i, j in pairs:                                  # 줄 수가 그대로인 채 세 번 넘게 오간 짝은 몫이 흔들려도 믿는다(다카라는 반기마다 세 부문의 이름표가 돌아간다)
            often = len(logs[(i, j)]) > 2 and len(lost) == len(new)
            s, known = like(nick[i], nick[j]), proof(i, j, b) if half and not often else None
            if known or known is None and believable(s, 0 if often else move, half) or known is False and s is not None and s >= .55:
                trust.append((i, j))
        for i, j in trust:
            i, j = root(i), root(j)
            if i != j and not at[i] & at[j]:
                to[i] = j
                at[j] |= at[i]
                out.append((i, j, (0, 0)))
    return out


def subtotals(box):
    """작은 계 줄 — 매출과 이익이 **함께** 다른 줄 둘~여섯의 합과 같은 것(TOTO 「글로벌 주택설비」 = 일본 + 중국 + 미주 + 아시아 + 유럽)."""
    out = []
    for p, (r, o) in box.items():
        rest = [k for k in box if k != p and box[k][0] is not None and box[k][1] is not None][:11]
        if not r or not o or len(rest) < 2:
            continue
        for n in range(2, min(6, len(rest)) + 1):
            if any(abs(sum(box[k][0] for k in c) - r) <= 1.5e6 * (n + 1) and abs(sum(box[k][1] for k in c) - o) <= 1.5e6 * (n + 1)
                   for c in itertools.combinations(rest, n)):
                out.append(p)
                break
    return out


def leak(eq, fy, n, i):
    """판이 엇갈린 누계끼리 빼 만든 분기 n 에 **사업부 사이로 옮겨 간 몫**이 섞였나(0~1). i=0 매출 · 1 이익. 못 재면 1.

    옮겨 간 금액은 통째로 그 분기에 몰려, 한 사업부의 그 분기 비중이 튀고 다른 사업부가 그만큼 준다.
    그 회사의 다른 해 같은 분기 비중(회사 전체의 계절성을 뺀 것)에서 벗어난 몫을 잰다."""
    def year(y):
        qs = eq.get(y) or {}
        if any(q not in qs for q in (1, 2, 3, 4)):
            return None
        return ({k: sum((qs[q].get(k) or (0, 0))[i] or 0 for q in (1, 2, 3, 4)) for k in qs[n]}, {k: v[i] or 0 for k, v in qs[n].items()})
    me = year(fy)
    if not me:
        return 1
    ann, last = me
    size, tilt = sum(abs(v) for v in ann.values()) or 1, sum(last.values()) / (sum(ann.values()) or 1)
    rest = [x for x in (year(y) for y in eq if y != fy) if x]
    out = 0
    for k, a in ann.items():
        if a <= 0:
            continue
        b = [l[k] / t[k] - sum(l.values()) / (sum(t.values()) or 1) for t, l in rest if t.get(k, 0) > 0]
        out += abs(last[k] - ((median(b) if len(b) >= 2 else 0) + tilt) * a)
    return out / 2 / size


def slip(eq, fy, n, op):
    """판이 엇갈린 채 뺀 분기 n 의 본사 비용(사업부 이익 합 − 회사 이익)이 그해 다른 분기와 얼마나 동떨어졌나 — 그해 이익 크기에 견준 몫. 못 재면 0.

    leak 은 사업부 사이로 옮겨 간 몫만 본다. 이익 잣대가 통째로 바뀐 해(후지쓰 FY2020 — 본사 비용을 부문에 나눠 실었다)는 이것으로만 보인다.
    그해 결산단신을 읽어 참값을 아는 2,201해에 대 보니 0.10 을 넘으면 다섯에 하나가 틀린 분기였다. op = {분기: 회사 이익}."""
    qs = eq.get(fy) or {}
    gap = {q: sum(v[1] or 0 for v in t.values()) - op[q] for q, t in qs.items() if op.get(q) is not None}
    if n not in gap or len(gap) < 3:
        return 0
    return abs(gap[n] - median(g for q, g in gap.items() if q != n)) / (sum(abs(v[1] or 0) for t in qs.values() for v in t.values()) or 1)


def near_size(cells, c, t, k, s):
    """닮은 이름으로 이을 때 크기가 말이 되나 — 가장 가까운 앞 칸(또는 한 해 전 같은 분기)의 분기당 매출과 견준다.

    거의 같은 이름이면 1/4~4배, 닮기만 한 이름이면 0.6~1.7배다. 닮은 이름으로 크기가 뛴 짝은 거의 다 딴 사업부였다(실측 191짝: 히타치 インダストリー → コネクティブインダストリーズ 3.2배,
    교세라 ドキュメントソリューション → ソリューション 2.8배, 후지쓰 テクノロジーソリューション → サービスソリューション 0.6배)."""
    b, rs = cells[t][k][0], []
    for at in dict.fromkeys((c["at"][-1], (t[0] - 1, t[1]))):
        n = next((x for x in c["n"] if x in cells.get(at, ())), None) if at in c["at"] else None
        a = cells[at][n][0] if n else None
        if a and b and a > 0 and b > 0:
            rs.append((b / t[1]) / (a / at[1]))
    return not rs or any((.25 <= r <= 4) if s >= .95 else (.6 <= r <= 1.7) for r in rs)


# ── T·L: 결산단신 부문 표 ───────────────────────────────────────────
def ytd(docs, endmon):
    """공시의 누계 표들 -> (이번 기간 끝, 그 표의 끝날(월말), 표). 석 달 단독 칸은 빼고 회계연도 첫날부터 센 것만."""
    for e, d in docs.items():
        for s, row in d["s"].items():
            st, en = s.split("/")
            m = months(st, en)
            if m and int(snap((day(st) - timedelta(days=1)).isoformat())[5:7]) == endmon:
                yield e, snap(en), row


def tidy(label):
    """XBRL 라벨 -> 사업부 이름. 「フルサービスキャリア事業、報告セグメント [メンバー]」 -> 「フルサービスキャリア事業」"""
    x = re.sub(r"[\s　]*[\[［(（]?(メンバー|Member)[\]］)）]?$", "", (label or "").strip())
    return re.sub(r"[、，,\s　]*(報告)?セグメント$", "", x).strip()


def split_tags(docs):
    """같은 태그가 공시마다 **다른 사업부**를 뜻하는 회사(무사시세이미쓰 — 연간 공시만 Europe 이 「アジア」다 · 다카라 · 시스테나).
    한 공시에서 A 태그가 단 이름을 다른 공시에서 B 태그가 달고 있고 A 는 거기서 다른 이름이면, A 를 「태그|이름」으로 가른다 — 안 가르면 유럽에서 아시아를 뺀다."""
    said, wear = {}, {}
    for e, d in docs.items():
        for n, ja in d["m"].items():
            x = nja(tidy(ja)) if ja and not OTHER.match(ja) else ""
            if x:
                said.setdefault(n, {}).setdefault(x, []).append(e)
                wear.setdefault((e, x), set()).add(n)
    odd = {n for n, by in said.items() if any(a != b and wear.get((e, a), set()) - {n} for a in by for b in by for e in by[b])}
    if not odd:
        return docs
    out = {}
    for e, d in docs.items():
        to = {n: f"{n}|{tidy(ja)}" for n, ja in d["m"].items() if n in odd and ja}
        out[e] = {**d, "m": {to.get(n, n): ja for n, ja in d["m"].items()},
                  "s": {s: {to.get(n, n): v for n, v in row.items()} for s, row in d["s"].items()}}
    return out


def unify(docs):
    """공시마다 부문 태그 이름이 조금씩 바뀐다(TOTO 중국 본토) -> 가장 자주 쓴 이름으로 모은 docs.

    같은 기간 칸의 매출·이익이 같거나 일본어 이름이 같고, **한 표에 함께 나온 적이 없을 때만** 한 부문이다."""
    docs = split_tags(docs)
    apart, proof, last = set(), [], {}
    spans, labels = {}, {}
    for e in sorted(docs):
        d = docs[e]
        for s, row in d["s"].items():
            apart |= {frozenset(x) for x in itertools.combinations(row, 2)}
            for n, v in row.items():
                last[n] = e
                if v[0] and len(v) > 1 and v[1] and abs(v[0]) >= 1e5:
                    spans.setdefault((s, v[0], v[1]), set()).add(n)
        for n, ja in d["m"].items():
            if ja and not OTHER.match(ja):
                labels.setdefault(nja(tidy(ja)), set()).add(n)
    for g in list(spans.values()) + list(labels.values()):
        proof += itertools.combinations(sorted(g), 2)
    # 잇단 두 공시에서 하나만 사라지고 하나만 생긴 짝 — 1분기·연간 공시만 다른 태그를 쓰는 회사(덴소 일본, 스바루 자동차, 소프트뱅크 미디어·EC).
    # 같은 기간을 두 이름으로 다 적었는데 값이 다르면 이름만 바뀐 것이 아니다
    now = {e: max(((s, r) for s, r in d["s"].items() if s.endswith(d_end(d))), key=lambda x: months(*x[0].split("/"))) for e, d in docs.items()}
    said = {}
    for d in docs.values():
        for s, row in d["s"].items():
            for n, v in row.items():
                if v[0]:
                    said.setdefault((n, s), v[0])
    clash = lambda n, m: any(k == n and (m, s) in said and abs(said[(m, s)] - v) > .03 * abs(v) for (k, s), v in said.items())    # noqa: E731
    bare = {}                                               # 「Business」 같은 말만 붙었다 떨어졌다 하는 태그(코카콜라보틀러스 「Vending Business」·「Vending」)
    for n in last:
        if nen(n) and not OTHER.match(n) and "|" not in n:
            bare.setdefault(nen(n), []).append(n)
    proof += [(x, y) for g in bare.values() for x, y in itertools.combinations(sorted(g), 2) if not clash(x, y) and not clash(y, x)]
    es, seen = sorted(docs), {}
    for e in es:
        for n in now[e][1]:
            seen.setdefault(n, set()).add(e)
    for a, b in zip(es, es[1:]):
        (sa, ra), (sb, rb) = now[a], now[b]
        x, y = [n for n in ra if n not in rb and ra[n][0]], [n for n in rb if n not in ra and rb[n][0]]
        ma, mb = months(*sa.split("/")), months(*sb.split("/"))
        if not x or not y or not ma or not mb:
            continue
        rate = {(n, m): (rb[m][0] / mb) / (ra[n][0] / ma) for n in x for m in y if not clash(n, m)}
        proof += [(n, m) for n, m in match(rate, x, y) if weave(seen[n], seen[m])]      # 1분기만 딴 태그를 쓰는 회사(도소 「Chloro And Alkali」·「Functional Goods」)
        if len(x) != len(y):
            continue
        if len(x) == 1:
            proof += [p for p, r in rate.items() if .6 <= r <= 1.7]
            continue
        # 여럿이 함께 바뀌었으면(8032 — 다섯 부문 태그를 통째로 바꿨다) 한 달 매출이 25% 안인 짝이 서로 하나뿐일 때만
        ok = [p for p, r in rate.items() if .8 <= r <= 1.25]
        if len(ok) == len(x) and len({n for n, _m in ok}) == len({m for _n, m in ok}) == len(x):
            proof += ok
    # 같은 기간을 두 공시가 적었는데 이름만 다르면(소지쓰 — 항공·인프라 두 부문의 이름을 해마다 바꾼다) 값이 4분의 1 안에서 하나씩 짝지어질 때 같은 사업부다
    twice = {}
    for e in es:
        for s, row in docs[e]["s"].items():
            twice.setdefault(s, []).append(row)
    for a, b in (p for rows in twice.values() for p in itertools.combinations(rows, 2)):
        x, y = [n for n in a if n not in b and a[n][0]], [n for n in b if n not in a and b[n][0]]
        ok = [(n, m) for n in x for m in y if .75 <= b[m][0] / a[n][0] <= 1.33]
        if 0 < len(x) == len(y) == len(ok) <= 3 and len({n for n, _m in ok}) == len({m for _n, m in ok}) == len(x):
            proof += ok
    home = {n: {n} for n in last}
    for x, y in proof:
        if x in home and y in home and home[x] is not home[y] and not any(frozenset((p, q)) in apart for p in home[x] for q in home[y]):
            both = home[x] | home[y]
            for n in both:
                home[n] = both
    often = Counter(n for d in docs.values() for n in {n for row in d["s"].values() for n in row})
    to = {n: max(g, key=lambda k: (often[k], last[k], k)) for n, g in home.items()}
    if all(a == b for a, b in to.items()):
        return docs
    return {e: {**d, "m": {to.get(n, n): ja for n, ja in d["m"].items()}, "s": {s: {to[n]: v for n, v in row.items()} for s, row in d["s"].items()}}
            for e, d in docs.items()}


LIKE_OP = ("영업이익", "조정 영업이익", "부문이익", "EBIT", "조정 EBIT")


def pick_basis(docs, hist, endmon=0):
    """공시마다 이익이 여럿일 때 어느 줄을 쓸지 -> {이번 기간 끝: 이익 칸 번호}, 종류.

    이력(E)이 있으면 **그 이력과 같은 값인 이익**을 쓴다 — 2018년부터 이어지는 줄이 중간에 다른 이익으로 바뀌면 안 된다.
    없으면 순위대로(영업이익 먼저). 회사가 이익 이름을 바꿔 그 종류가 없는 공시(도시바 FY2027 「조정 영업이익」)는 같은 식구의 이익으로 잇고 점선을 긋는다.
    -> (…, 이력과 맞았나: True·False·None(견줄 칸 없음), {이번 기간 끝: 갈아탄 종류})"""
    kinds, fit, n, tried = {}, Counter(), Counter(), set()
    told = {}
    for e, d in docs.items():
        for t, b in zip(d["t"], d["b"]):
            told.setdefault(t, Counter())[b] += 1
    # 같은 태그인데 머리글을 못 읽은 공시만 '부문이익' 으로 남는 일이 있다 — 그 태그에서 가장 많이 나온 또렷한 종류로 모은다
    name = {t: next((b for b, _c in c.most_common() if b != "부문이익"), "부문이익") for t, c in told.items()}
    for e, d in docs.items():
        for i, t in enumerate(d["t"]):
            kinds.setdefault(name[t], {}).setdefault(e, i)
            n[name[t]] += 1
    for e, en, row in ytd(docs, endmon) if hist else ():
        box, vint = hist.get(en) or ({}, "")
        a = [round(v[1] / 1e6) for v in box.values() if v[1]]
        if len(a) < 2:
            continue
        for i, t in enumerate(docs[e]["t"]):
            b = [round(r[1 + i] / 1e3) for r in row.values() if r[1 + i]]
            fit[name[t]] += len(set(a) & set(b)) >= max(2, .6 * len(a)) or \
                len(a) == len(b) and sum(abs(x - y) for x, y in zip(sorted(a), sorted(b))) <= .05 * sum(abs(x) for x in a)
        if vint == ("A" if snap(e) == en else "B"):         # 판이 다르면 안 맞는 것이 당연하다(사업부를 다시 나눈 해) — 같은 판에서만 "안 맞는다" 고 말한다
            tried.add((e, en))
    order = [name[t] for d in sorted(docs.values(), key=lambda d: d["d"], reverse=True) for t in d["t"]]
    order = list(dict.fromkeys(order))
    if not order:
        return {}, None, None, {}
    top = max(docs)
    best = max((b for b in order), key=lambda b: (fit[b] > 0, fit[b] if fit[b] > 0 else 0, b in name.values() and top in kinds[b],
                                                  n[b] >= .6 * len(docs), -order.index(b)))
    last = max(kinds[best])                             # 그 뒤로는 아예 안 적는다(호야 — 2026년 4월부터 세전이익 대신 영업이익) → 영업이익으로 잇고 점선
    swap = {e: next((name[t] for t in docs[e]["t"] if name[t] in LIKE_OP), None) for e in docs if e not in kinds[best] and (best in LIKE_OP or e > last)}
    swap = {e: b for e, b in swap.items() if b}
    return {**kinds[best], **{e: kinds[b][e] for e, b in swap.items()}}, best, fit[best] > 0 or (False if tried else None), swap


def tanshin(docs, col):
    """{이번 기간 끝: 공시} -> [(회계연도 시작, 판 A|B, {달 수: 누계 표, "q": {…}})] 를 {(시작, 판): 누계} 로."""
    out = {}
    for e, d in docs.items():
        if e not in col:
            continue
        i = 1 + col[e]
        spans = {}
        for s, row in d["s"].items():
            st, en = s.split("/")
            m = months(st, en)
            tab = {n: (None if r[0] is None else r[0] * 1e3, None if r[i] is None else r[i] * 1e3) for n, r in row.items()
                   if not NOT_SEG.search(n) and (r[i] is not None or r[0])}
            if m and sum(v[1] is not None for v in tab.values()) >= 2:
                spans[(st, en, m)] = tab
        now = [k for k in spans if k[1] == e]
        if not now:
            continue
        full = max(now, key=lambda k: k[2])                # 이번 해 누계
        gap = day(e) - timedelta(days=365)
        was = [k for k in spans if abs((day(k[1]) - gap).days) <= 10]
        for vint, ks in (("A", now), ("B", was)):
            if not ks:
                continue
            f = max(ks, key=lambda k: k[2])
            if f[2] != full[2]:
                continue
            box = out.setdefault((snap((day(f[0]) - timedelta(days=1)).isoformat()), vint), {})
            box[f[2]] = spans[f]
            for k in ks:
                if k[2] == 3 and f[2] > 3:
                    box.setdefault("q", {})[f[2]] = spans[k]
    return out


def strays(docs, col, usual):
    """결산월을 바꾼 해의 짧은 결산(다이후쿠 2024-04~12) -> {끝날: 석 달 표}. 다음 해 공시의 전년 칸에만 누계로 남고 끝날도 달 수도 올해 칸과 달라 tanshin 이
    전년 칸으로 못 알아본다. 회계연도 첫날이 그 회사의 여느 해와 다른 누계만 모아 같은 첫날끼리 뺀다."""
    box, out = {}, {}
    for e, d in docs.items():
        for s, row in d["s"].items() if e in col else ():
            st, en = s.split("/")
            m, i = months(st, en), 1 + col[e]
            if m and en < e and int(snap((day(st) - timedelta(days=1)).isoformat())[5:7]) not in usual:
                box.setdefault(st, {})[m] = snap(en), {n: tuple(None if x is None else x * 1e3 for x in (r[0], r[i])) for n, r in row.items() if not NOT_SEG.search(n) and r[i] is not None}
    for c in box.values():
        for m, (end, t) in c.items():
            if m > 3 and (m - 3 not in c or set(c[m - 3][1]) != set(t)):
                continue
            was = c[m - 3][1] if m > 3 else {}
            if len(t) > 1:
                out[end] = {n: tuple(None if x is None or y is None else x - y for x, y in zip(v, was.get(n, (0, 0)))) for n, v in t.items()}
    return out


def gulf(x, y, i):
    """같은 기간을 적은 두 표가 사업부별로 얼마나 다른가(0~1). i=0 매출 · 1 이익."""
    v = lambda t, k: (t.get(k) or (0, 0))[i] or 0                                            # noqa: E731
    ks = set(x) | set(y)
    return sum(abs(v(x, k) - v(y, k)) for k in ks) / (sum(max(abs(v(x, k)), abs(v(y, k))) for k in ks) or 1)


def turns_of(tab, label=str, traded=(), **kw):
    """사업부 기준이 **어느 공시에서** 바뀌었나 -> {공시 번호: 크게 바뀌었나}. 공시 번호 = 4×회계연도 + 분기, tab = {공시 번호: {"A": 올해 누계, "B": 전년 누계}}.

    한 공시의 두 칸은 같은 기준이다. 그래서 같은 기간을 그해 공시(A)와 이듬해 공시(B)가 다르게 적었으면 그 네 공시 사이 어디선가 바뀐 것이고, 똑같이 적었으면
    그 사이에는 안 바뀐 것이다. 분기 넷의 답을 겹쳐 가장 적은 수의 공시로 다 풀리는 자리를 찾는다. 대개 1분기 공시지만 2·3분기(인프로니어 · 소프트뱅크그룹
    AI컴퓨팅 · 나브테스코)나 연간 공시(파나소닉 · MS&AD)에서 바꾸는 회사가 있다 — 그 해를 누계끼리 빼면 옛 기준과 새 기준이 섞인다.
    1분기가 아닌 자리는 흔적이 있을 때만 고른다: 이름이 갈렸다 · 누계 매출이 줄거나 사업부가 사라졌다 · 두 칸의 분기 비중이 함께 튀었다 ·
    같은 공시의 석 달 칸("qA" "qB")을 누계에서 빼도 앞 공시의 누계가 안 나온다. traded = 사업부를 사고판 것으로 이미 밝혀진 공시."""
    test = {}
    for s in tab:
        a, b = tab[s].get("A"), (tab.get(s + 4) or {}).get("B")
        if a and b and not (set(a) != set(b) and still(b, a)):                            # 판 사업부만 빠진 것은 기준이 바뀐 것이 아니다
            r, o = gulf(a, b, 0), gulf(a, b, 1)
            test[s] = 3 if r > .05 or o > .10 or lump(a, b) else 1 if r > .01 or o > .04 else -2 if r <= .003 and o <= .02 else 0
    if max(test.values(), default=0) < 1:
        return {}

    def trace(s, v):
        """그 공시에서 표가 끊긴 흔적 -> (줄거나 사라진 사업부의 몫, 분기 비중이 뛴 만큼, 석 달 칸이 말해 준 것 1 끊겼다 · -1 이어졌다 · 0 모른다) | None(견줄 앞 공시가 없다)"""
        now, was, one_ = tab[s].get(v), (tab.get(s - 1) or {}).get(v), tab[s].get("q" + v)
        if s % 4 == 1 or not now or not was:
            return None
        if one_:
            back = {k: tuple((now[k][i] or 0) - (one_.get(k, (0, 0))[i] or 0) for i in (0, 1)) for k in now}
            r, o = gulf(was, back, 0), gulf(was, back, 1)
            return 0, 0, 1 if r > .02 or o > .03 or lump(was, back) else -1 if r <= .005 and o <= .01 else 0
        full = sum(abs(x[0] or 0) for x in was.values()) or 1
        drop = {k: (was[k][0] or 0) - (now.get(k, (0, 0))[0] or 0) for k in was}
        # 누계 매출은 줄 수 없다 — 준 줄은 이번 분기에도 앞만큼 벌었어야 할 몫까지 끊긴 것이다(미쓰비시중공업 2025 반기: 물류 2,979억 → 2,798억 엔. 준 것만 재면 1.5% 라 못 봤다). 투자 사업만은 줄 수도 있다
        fell = sum(d + (was[k][0] or 0) / ((s - 1) % 4) for k, d in drop.items() if d > (.5 * (was[k][0] or 0) if INVEST.search(label(k)) else 0))
        d = cut(now, was, **kw)
        if not d:
            return fell / full, .1, 0
        n = sum(abs(x[0] or 0) for x in d.values()) or 1
        return fell / full, sum(abs(((d.get(k) or (0, 0))[0] or 0) / n - (was.get(k, (0, 0))[0] or 0) / full) for k in set(d) | set(was)) / 2, 0
    cost, seen = {}, {s: [x for x in (trace(s, "A"), trace(s, "B")) if x] for s in sorted(tab)[1:]}
    usual = median(min(x[1] for x in t) for t in seen.values() if t) if any(seen.values()) else 0
    for s, t in seen.items():
        a, b = tab[s].get("A") or {}, (tab.get(s - 1) or {}).get("A") or {}
        swap = a and b and share(a, [k for k in a if k not in b]) > .05 and share(b, [k for k in b if k not in a]) > .05
        rows = [[{k for k, x in tab[z][v].items() if x[0] or x[1]} for z in (s - 1, s)] for v in "AB" if tab[s].get(v) and (tab.get(s - 1) or {}).get(v)]
        shift = len(rows) == 2 and all(x != y for x, y in rows)                             # 올해 칸도 전년 칸도 앞 공시와 사업부 목록이 다르다(코나미 3분기 「その他」)
        sold = s in traded or (tab.get(s - 4) or {}).get("A") and tab[s].get("B") and still(tab[s]["B"], tab[s - 4]["A"])
        if s % 4 == 1:
            cost[s] = -.1 if swap else .3 if shift else .7
        elif any(x[2] == 1 for x in t) or t and all(x[0] > .02 for x in t) and not sold:
            cost[s] = -.3
        elif any(x[2] == -1 for x in t):
            continue
        elif shift and not sold:
            cost[s] = .2
        else:
            cost[s] = 1.7 - (.9 if swap else 0) - min(.6, 6 * max(0, min((x[1] for x in t), default=0) - usual))
    best = None
    for n in (1, 2, 3):
        for pick in itertools.combinations(sorted(cost), n):
            c = sum(cost[p] for p in pick)
            for s, t in test.items():
                hit = any(s < p <= s + 4 for p in pick)
                c += t if t > 0 and not hit else 2 if t < 0 and hit else 0
            if best is None or c < best[0] - 1e-9:
                best = c, pick
    pick = best[1] if best else ()
    return {p: cost[p] < 0 or any(t == 3 and [x for x in pick if s < x <= s + 4] == [p] for s, t in test.items()) for p in pick}


def settle(fy, turns, *sources, **kw):
    """기준이 바뀐 공시(turns)가 한 해의 칸들 사이에 낀 해 -> {분기: (석 달 표, 기준 번호, 결산단신 표만으로 냈나)}.

    sources = (누계 {달 수: 표, "q", "x"}, 그 칸이 온 공시가 몇 분기 뒤 것인가(올해 칸 0 · 전년 칸 4), 결산단신인가) — 뒤에 온 것이 이긴다.
    **같은 기준의 누계끼리만** 빼고, 기준은 한 방향으로만 넘어가게 고른다(많이 차는 길 → 적게 갈아타는 길 → 새 기준). 섞어 빼야만 나오는 분기는 비운다.
    같은 기준이라도 올해 칸끼리·전년 칸끼리 뺀 것이 먼저다 — 「그 외」 가 조금 옮겨 간 것은 기준이 바뀐 것으로 안 보지만 섞어 빼면 그 줄에 다 몰린다(미쓰비시중공업 2Q25 「その他」 29억 ↔ 346억 엔)."""
    sets, ours, alone = {}, {}, {}
    for c, lag, tdnet in sources:
        for m in (3, 6, 9, 12):
            g = sum(p <= 4 * fy + m // 3 + lag for p in turns)
            for key, tab in (("", c), ("q", c.get("q") or {}), ("x", c.get("x") or {})):
                if m in tab:
                    for box in (sets.setdefault(g, {}), alone.setdefault((g, -lag), {})):
                        (box if not key else box.setdefault(key, {}))[m] = tab[m]
                    if not key:
                        ours[(g, m)] = tdnet
    got = {g: quarters_of(c, **kw) for g, c in sets.items()}
    for (g, _lag), c in sorted(alone.items()):
        got[g].update(quarters_of(c, **kw))
    ways = [w for w in itertools.product(*([g for g in got if q in got[g]] + [None] for q in (1, 2, 3, 4)))
            if (x := [g for g in w if g is not None]) == sorted(x)]
    best = max(ways, key=lambda w: (sum(g is not None for g in w), -len({g for g in w if g is not None}), sum(g or 0 for g in w)))
    return {q: (got[g][q], g, all(ours.get((g, m), True) for m in (3 * q, 3 * q - 3))) for q, g in enumerate(best, 1) if g is not None}


def lump(a, b):
    """두 표의 합은 비슷해도 한 사업부가 크게 달라졌나 — 큰 사업부 하나(비전펀드)가 나머지의 변화를 가린다."""
    for i, own, low in ((0, .15, .02), (1, .5, .05)):
        size = max(sum(abs(v[i] or 0) for v in t.values()) for t in (a, b)) or 1
        for k in set(a) | set(b):
            x, y = (a.get(k) or (0, 0))[i] or 0, (b.get(k) or (0, 0))[i] or 0
            if abs(x - y) > max(own * max(abs(x), abs(y)), low * size):
                return True
    return False


# ── 회사 하나 ───────────────────────────────────────────────────────
def one(hist, docs, fin, log=None, ann=None, old=None):
    """-> RAW 또는 (None, 까닭)"""
    docs = straighten(untangle(unify(docs)))
    read = lambda **kw: edinet(hist or {}, ann, old, **kw)                                   # noqa: E731
    eq, en_names, ecum, vint, risk, nick, shifted = read()
    # 결산월 — 결산단신이 있으면 그 날짜에서, 없으면 총매출과 맞춰 본다
    starts = Counter()
    for d in docs.values():
        full = [s.split("/") for s in d["s"] if s.endswith(d_end(d))]
        st = max(full, key=lambda x: months(*x))[0]        # 이번 기간 누계의 첫날
        starts[snap((day(st) - timedelta(days=1)).isoformat())[5:7]] += 1
    endmon = int(starts.most_common(1)[0][0]) if starts else (old or {}).get("m") or find_endmon(eq, fin)
    if not endmon:
        return None, "결산월 모름"
    up = year_off(eq, fin, endmon)
    if up:
        hist = {**hist, **{x: [[int(r[0]) + up, *r[1:]] for r in hist.get(x) or []] for x in ("q", "rows")}}
        ann = {str(int(y) + up): v for y, v in (ann or {}).items()}
        eq, en_names, ecum, vint, risk, nick, shifted = read()
    last = max([*fin, *docs], default="9999")
    written = {fy: m for y, m in ((old or {}).get("was") or {}).items() for fy in range(2000, int(y) + 1)}     # 총매출이 바꾼 뒤부터만 있는 회사는 손으로 적어 둔다(호리이푸드)
    for again in (False, True):
        was = written or end_months(eq, fin, endmon)        # 결산월을 바꾼 회사 — 그해 결산월로
        if was:
            was = sift(eq, ecum, fin, was, endmon)
        when = lambda fy, q: fq_end(fy, q, was.get(fy, endmon))                                 # noqa: E731
        rate = {(fy, q): sum(v[0] or 0 for v in t.values()) / f for fy, qs in eq.items() for q, t in qs.items() for f in [(fin.get(when(fy, q)) or {}).get("rev")] if f and f > 0}
        usual = median(rate.values()) if rate else 1
        edge = {y + i for y in was for j in (-1, 1) if was[y] != was.get(y + j, endmon) for i in (-1, 0, 1)}
        for fy, q in [(fy, q) for fy, qs in eq.items() for q in qs if when(fy, q) > last or fy in edge and abs(rate.get((fy, q), usual) - usual) > .04]:
            del eq[fy][q]                                   # 아직 안 온 분기(결산월을 바꾼 해는 이력의 해 이름이 겹친다) · 바꾼 해의 짧은 결산
        for t in [t for t in ecum if when(*t) > last]:
            del ecum[t]
        if again or len(rate) < 3 or sorted(rate.values())[-3] <= 1.05:
            break
        eq, en_names, ecum, vint, risk, nick, shifted = read(tops=True)        # 작은 계가 부문처럼 섞였다 — 몇 해만 그런 회사도 있다(니테라 「테크니컬 세라믹스」 = 세라믹 + 반도체, 2019년까지)
    torn = lacking(ecum, fin, when)
    for fy, q in torn:
        for x in (q, q + 1):                                # 다음 분기는 줄 빠진 누계를 뺀 값이라 그 줄이 통째로 몰린다
            (eq.get(fy) or {}).pop(x, None)
    has_op = any(v[1] for t in ecum.values() for v in t.values())
    hist_by_end = {when(fy, q): t for (fy, q), t in ecum.items()}
    col, basis, agree, swap = pick_basis(docs, {when(fy, q): (t, vint[(fy, q)]) for (fy, q), t in ecum.items()} if has_op else None, endmon)
    if agree is False:                                      # 이력의 이익이 결산단신의 어느 이익과도 안 맞는다 — 다른 이익을 한 줄에 잇지 않는다
        has_op = False
    t_label = {}
    for d in docs.values():
        for n, ja in d["m"].items():
            if tidy(ja) and not NOT_SEG.search(tidy(ja)) and not re.search(r"(セグメント|部門)?(合計|計)$", tidy(ja)):      # 에네오스는 태그 넷의 라벨이 다 「報告セグメント合計」 다
                t_label.setdefault(n, tidy(ja))
    # E 의 사업부 <-> 결산단신 부문: 같은 기간 누계의 값이 같으면 같은 사업부다(이름은 재료마다 다르다)
    same = lambda x, y: x is not None and y is not None and abs(y) >= 1e4 and abs(x / 1e3 - y) <= max(1000, abs(y) * 1e-4)   # noqa: E731
    for _round in range(2):
        votes, seen, twin = Counter(), set(), {}
        for e, en, row in ytd(docs, endmon):
            seen |= set(row)
            for c, (r, o) in (hist_by_end.get(en) or {}).items():
                for n, v in row.items() if e in col else ():
                    k = same(r, v[0]) + same(o, v[1 + col[e]])
                    if k:
                        votes[(c, n)] += k
                    if k == 2:
                        twin.setdefault(c, set()).add(n)
        # 이력의 한 사업부와 매출·이익이 다 맞는 태그가 둘이고 한 표에 같이 나온 적이 없으면 같은 사업부다(닛산화학 — 연간만 「Agrochemicals」, 분기는 「Agricultural Chemicals」)
        near = {frozenset(x) for d in docs.values() for row in d["s"].values() for x in itertools.combinations(row, 2)}
        often = Counter(n for d in docs.values() for row in d["s"].values() for n in row)
        to = {}
        for ns in twin.values():
            keep = max(ns, key=lambda n: (often[n], n))
            to.update({n: keep for n in ns if n != keep and frozenset((n, keep)) not in near and n not in to and keep not in to})
        if not to:
            break
        docs = {e: {**d, "m": {to.get(n, n): ja for n, ja in d["m"].items()}, "s": {s: {to.get(n, n): v for n, v in row.items()} for s, row in d["s"].items()}} for e, d in docs.items()}
    to_t, at = {}, {}
    for t, box in ecum.items():
        for c in box:
            at.setdefault(c, set()).add(t)
    free = lambda c, n: not any(m == n and at.get(x, set()) & at.get(c, set()) for x, m in to_t.items())   # noqa: E731
    for (c, n), _k in votes.most_common():                  # 이력에서 이름이 갈려 둘이 된 사업부는 한 부문에 함께 붙는다(같은 분기에 같이 나온 적이 없을 때만)
        if c not in to_t and free(c, n):
            to_t[c] = n
    held, cells_t = {}, {}                                  # 태그 -> 올해 칸으로 덮인 기간들 · {끝날: 분기당 매출}
    for e, d in docs.items():
        for s_, row in d["s"].items():
            st, en = s_.split("/")
            for n in row if en == e else ():
                held.setdefault(n, []).append((st, e))
    for _e, en, row in ytd(docs, endmon):
        for n, v in row.items():
            cells_t.setdefault(n, {})[en] = v[0] and v[0] * 1e3
    size_at = lambda c, t: (ecum[t][c][0] or 0) / t[1]        # noqa: E731

    def fits(c, n, s):
        """값이 아니라 이름만으로 태그에 붙여도 되나. 이력 안에서 딴 사업부로 갈라 둔 둘을 태그 이름이 도로 합치면 줄 하나에 다른 두 사업부가 앉는다
        (시세이도 트래블리테일 → 중국·트래블리테일, 젠쇼 외식 → 레스토랑, 시나넨 비에너지 → Energy)."""
        mine, lab = en_names[c], (t_label.get(n, ""), n)
        if all(any(OTHER.match(x or "") for x in y) for y in (mine, lab)):
            return True
        for t in at[c]:                                     # 같은 기간의 값이 둘 다 있는데 어긋난다
            v = (cells_t.get(n) or {}).get(when(*t))
            if s < 1 and v and size_at(c, t) and not .8 <= v / t[1] / size_at(c, t) <= 1.25:
                return False
        cover = s >= 1 and any(st <= when(*t) <= e for t in at[c] for st, e in held.get(n, ()))      # 그 태그를 쓰던 해의 분기다
        for x in [x for x, m in to_t.items() if m == n and at.get(x)]:
            theirs = en_names[x]
            if not (mine[0] and theirs[0] or mine[1] and theirs[1]) or s >= 1 and mine[0] and nja(mine[0]) == nja(lab[0]):
                continue                                    # 하나는 일본어 이름뿐, 하나는 영어 이름뿐이라 이력에서는 견줄 수 없었다 · 공시의 일본어 라벨과 똑같다
            a, b = min(((t, u) for t in at[c] for u in at[x]), key=lambda p: (abs(sum(z * w for z, w in zip((4, 1), (p[1][0] - p[0][0], p[1][1] - p[0][1])))), p))
            r = size_at(x, b) / size_at(c, a) if size_at(c, a) else 0
            if not r:
                if s < 1:
                    return False
                continue
            if not cover and (r < 0 or abs((b[0] - a[0]) * 4 + b[1] - a[1]) > 5 or not (.8 <= r <= 1.25 if s < 1 else .5 <= r <= 2)):
                return False
            far = lambda q: max(q, 1 / q)                    # noqa: E731
            if r > 0 and any(m != n and min(at[z]) == min(at[x]) and size_at(z, min(at[z])) > 0 and size_at(c, a) > 0 and far(size_at(z, min(at[z])) / size_at(c, a)) < far(r) / 1.08 for z, m in to_t.items() if at.get(z)):
                return False                                # 태그만 옛것을 돌려 쓴 회사(다이도메탈) — 같은 때 시작한 딴 사업부의 크기가 더 맞는다
        return True
    for need, by in ((1.0, lambda c: [en_names[c]]), (1.0, lambda c: nick.get(c, ())), (.8, lambda c: [en_names[c]])):      # 값으로 못 이은 것은 이름으로 — 지금 이름, 옛 이름, 닮은 이름 차례
        for c in en_names:
            if c in to_t or c not in at:                    # 딴 사업부에 합쳐져 빈 번호가 닮은 이름을 가로채면 줄 이름이 바뀐다(덴쇼전기 — 일본 줄이 「アメリカ成形」)
                continue
            got = sorted(((max((alike(nm, (t_label.get(n, ""), n)) for nm in by(c)), default=0), n) for n in seen if free(c, n)), reverse=True)
            if got and got[0][0] >= need and (len(got) < 2 or got[1][0] < got[0][0]) and fits(c, got[0][1], got[0][0]):
                to_t[c] = got[0][1]
    ren = lambda t: {to_t.get(c, c): v for c, v in t.items()}                                # noqa: E731
    told = lambda t: any(v[1] is not None for v in t.values())                               # noqa: E731
    eq = {fy: {q: ren(t) for q, t in qs.items() if told(t)} for fy, qs in eq.items()} if has_op else {}
    cum = {k: ren(t) for k, t in ecum.items() if told(t) and k not in torn} if has_op else {}
    # 판이 엇갈린 채 뺀 분기 — 옮겨 간 몫이 보이거나 재 볼 수 없으면 비운다(문턱은 LEAK 의 실측)
    aim = "ni" if basis in ("순이익", "조정 순이익") or (old or {}).get("b") in ("순이익", "조정 순이익") else "opi"
    all_op = lambda fy: {q: (fin.get(when(fy, q)) or {}).get(aim) for q in (1, 2, 3, 4)}      # noqa: E731
    bad = {(fy, q) for fy, q in risk if q in (eq.get(fy) or {}) and (leak(eq, fy, q, 0) > LEAK[0] or leak(eq, fy, q, 1) > LEAK[1] or slip(eq, fy, q, all_op(fy)) > SLIP)}
    level = lambda k, fy, q: sorted(abs(v[0]) for n in (-4, -3, -2, -1, 1, 2, 3, 4) if (v := ((eq.get(fy + (q - 1 + n) // 4) or {}).get((q - 1 + n) % 4 + 1) or {}).get(k)) and v[0])     # noqa: E731
    lump = lambda t, past, fy, q: past and any(share(t, {k}) > .005 and (z := level(k, fy, q)) and abs(t[k][0] or 0) > (1 + .6 * (q - 1)) * z[len(z) // 2] for k in set(t) - set(past))     # noqa: E731
    bad |= {(fy, q) for fy, qs in eq.items() for q, t in qs.items() if q > 1 and lump(t, cum.get((fy, q - 1)), fy, q)}     # 앞 누계에 없던 줄이 석 달 치가 아니라 누계째 섰다(기토쿠 2025 2분기 식품 15억 엔 — 새로 산 사업부는 앞뒤 한 해와 크기가 맞는다)
    for fy, q in bad:
        del eq[fy][q]
    # 한 해를 한 판으로 — 결산단신(A 올해 칸, B 다음 해 공시의 전년 칸) 먼저, 없으면 EDINET
    tq, mon = {}, {}
    for (st, v), c in tanshin(docs, col).items():
        tq.setdefault(day(st).year + 1, {})[v] = c          # 시작 전날이 결산일 — 다음 해가 끝나는 해다
        mon[day(st).year + 1] = int(st[5:7])                # 그해의 결산월. 결산월을 막 바꾼 회사는 해마다 다르다(타이미 10월 → 4월 — 하나로 놓으면 2026-07 분기가 2027-01 에 앉는다)
    tend = lambda fy, q: fq_end(fy, q, mon.get(fy, was.get(fy, endmon)))                         # noqa: E731
    for fy, by in tq.items():
        ca, past = by.get("A") or {}, tq.get(fy - 1) or {}
        for m in (6, 9, 12):
            small = ca.get(m - 3) or cum.get((fy, m // 3 - 1))
            now, then = (past.get("B") or {}).get(m), (past.get("A") or {}).get(m) or cum.get((fy - 1, m // 3))
            if m not in ca or not small or not now or set(ca[m]) == set(small):
                continue
            gone, new = {k for k in small if k not in ca[m]}, {k for k in ca[m] if k not in small}
            if gone and new:                                # 둘 다 있으면 사고판 것이 아니라 공시마다 태그 이름이 다른 것이다(닛산화학 연간 「Agrochemicals」) — 앞 누계를 0 으로 보면 한 해가 한 분기로 선다
                continue
            if gone and then and still(now, then) or new and not any(v[0] or v[1] for k, v in now.items() if k in new or k not in small):
                ca.setdefault("x", {})[m] = gone, new
    names_ = lambda k: " ".join((*en_names.get(k, ()), t_label.get(k, ""), k if isinstance(k, str) else ""))           # noqa: E731
    who = lambda k: en_names[k] if k in en_names else (t_label.get(k, ""), k)                 # noqa: E731
    tab = {}                                                # 공시 번호로 다시 세운 누계표 — 기준이 어느 공시에서 바뀌었나를 본다
    for fy, by in tq.items():
        for v, c in by.items():
            for m in (3, 6, 9, 12):
                for key, t in ((v, c.get(m)), ("q" + v, (c.get("q") or {}).get(m))):
                    if t:
                        tab.setdefault(4 * fy + m // 3 + (4 if v == "B" else 0), {})[key] = t
    turns = sorted(p for p, big in turns_of(tab, names_, {4 * fy + m // 3 for fy, by in tq.items() for m in (by.get("A") or {}).get("x") or ()}, who=who).items() if big)
    inside = lambda fy: any(4 * fy + 1 < p <= 4 * fy + 4 or 4 * fy + 5 < p <= 4 * fy + 8 for p in turns)               # noqa: E731
    table, turn, sure, fair, whole, gens, swing = {}, {}, set(), set(), {}, {}, set()
    # 새 기준이 시작된 해 -> 점선 글. 이익 이름을 바꾼 해는 그 이름을 적는다
    newly = {(day(min(s.split("/")[0] for s in docs[e]["s"] if s.endswith(d_end(docs[e])))) - timedelta(days=1)).year + 1: b
             for e, b in sorted(swap.items(), reverse=True)}
    say = lambda y: f"여기부터 {newly[y]}" if y in newly and newly.get(y - 1) is None and newly[y] != "부문이익" else (                 # noqa: E731
        "이익 기준 바뀜" if y in newly and newly.get(y - 1) is None else "사업부 기준 바뀜")
    clean_docs = not any(d.get("u") for d in docs.values())
    # 결산월을 바꾼 해는 이력의 2024년(2023-04~2024-03)과 결산단신의 2024년(2024-01~12)이 다른 기간이다(다이후쿠) — 따로 돈다
    both = lambda fy: fy in mon and mon[fy] != was.get(fy, endmon)                             # noqa: E731
    for fy, side in [(fy, x) for fy in sorted(set(eq) | set(tq)) for x in ("이력", "공시") if both(fy) or x == "이력"]:
        lone = bool(both(fy))
        ca, cb = ((tq.get(fy) or {}).get(v) or {} if not lone or side == "공시" else {} for v in "AB")
        e, ecs = (eq.get(fy) or {}, cum) if side == "이력" else ({}, {})
        end_of = when if side == "이력" else tend
        if inside(fy) and docs and agree is not False and (ca or cb):
            mine = [({3 * q: ecs[(fy, q)]}, 4 if vint.get((fy, q)) == "B" else 0, False) for q in (1, 2, 3, 4) if (fy, q) in ecs]
            for q, (t, g, tdnet) in settle(fy, turns, *mine, (cb, 4, True), (ca, 0, True), who=who).items():
                if not minus(t, names_):
                    end = end_of(fy, q)
                    table[end], gens[end] = t, g
                    (sure if tdnet and clean_docs else fair).add(end)
            continue
        a, b = quarters_of(ca, who=who), quarters_of(cb, who=who)
        # 이력의 결산단신 줄은 우리 표가 못 덮은 분기에만 쓴다. 먼저 같은 판의 누계로 빈 달을 메워 빼고(반기 공시만 있는 회사의 2분기), 그다음 그대로
        first = {q: t for q, t in e.items() if all(vint.get((fy, x)) != "B" for x in (q, q - 1) if x) or not docs}
        spare, late, near = {}, {id(t) for t in b.values()}, {}       # late = 다음 해 공시의 값, near = 같은 판의 결산단신·이력 누계를 섞어 뺀 것
        if docs and agree is not False:
            for v, c in (("A", ca), ("B", cb)):
                own = {3 * q: ecs[(fy, q)] for q in (1, 2, 3, 4) if (fy, q) in ecs and vint.get((fy, q)) == v}
                for q, t in quarters_of({**own, **c}, who=who).items():
                    if v == "A" and (3 * q in c or 3 * q - 3 in c):
                        near[q] = t
                    if q not in spare:
                        spare[q] = t
                        late |= {id(t)} if v == "B" else set()
            for q, t in e.items():
                spare.setdefault(q, t)
        own = {**first, **a}                                # 그해 공시의 올해 칸 — EDINET 도 같은 판이다
        for q, t in near.items():                           # 이력의 누계 줄에 사업부 하나가 빠졌으면(호코 2026 반기 섬유자재) 결산단신 누계로 뺀 쪽이 회사 매출과 맞는다
            tot, summed = (fin.get(end_of(fy, q)) or {}).get("rev"), lambda x: sum(v[0] or 0 for v in x.values())      # noqa: E731
            if q in own and q not in a and tot and abs(summed(t) / tot - 1) < .003 < .01 < abs(summed(own[q]) / tot - 1) and not minus(t, names_):
                own[q] = t
        ya, yb = ({m: t for m, t in c.items() if m in (3, 6, 9, 12)} for c in ({**{3 * q: ecs[(fy, q)] for q in (1, 2, 3, 4) if (fy, q) in ecs and vint.get((fy, q)) != "B"}, **ca}, cb))
        # 두 공시의 누계가 똑같은 달까지는 다음 해 공시끼리 뺀 것이 맞다 — 1분기에는 「그 외」에 넣었던 사업부를 반기부터 따로 낸 회사(콜로와이드 시그래스)는 그해 공시끼리 빼면 섞인다
        # (사업부가 늘어난 것이 아니면 이익까지 같을 때만 — JT 는 3분기에 의약을 빼고 이듬해 조정 영업이익의 정의도 바꿔, 매출만 보면 4분기만 옛 정의로 남는다)
        split = lambda m: gulf(ya[m], yb[m], 0) <= .003 and any(                                                        # noqa: E731
            set(ya[x]) != set(ya[m]) == set(yb[m]) == set(yb.get(x) or ()) and (set(ya[x]) < set(ya[m]) or gulf(ya[m], yb[m], 1) <= .003) for x in ya if x < m)
        tie = max((m for m in ya if m in yb and (split(m) or all(abs((x or 0) - (y or 0)) <= 1.01e6 for k in {*ya[m], *yb[m]} for x, y in zip(ya[m].get(k, (0, 0)), yb[m].get(k, (0, 0)))))), default=0)
        own.update({q: b[q] for q in own if 3 * q <= tie and q in b})
        # 다음 해에 사업부를 다시 나눴나(이름이 같아도 값이 옮겨 갔으면). 겹치는 분기가 없으면 누계로 본다(교쿠요 — 1·2분기는 새 기준, 3·4분기는 옛 기준만 있다)
        new = b and own and (moved(own, b) or not set(own) & set(b) and moved(ya, {m: t for m, t in yb.items() if m in ya and not (set(t) != set(ya[m]) and still(t, ya[m]))}))
        if new and not set(b) >= set(own):
            use = own                                       # 새 기준이 아직 몇 분기뿐이다 — 이 해는 옛 기준으로 둔다
        else:
            use = b if new or not own else {**b, **own}
            if new:
                turn[end_of(fy, 1)] = say(fy + 1)
        for q in [q for q in use if q in b and len(use) > 1]:           # 한 분기만 옛 기준이면(아사히 2025 1분기 — 2분기부터 나라 묶음을 바꿨다) 다음 해 공시가 다시 낸 값으로
            rest = [use[x] for x in use if x != q]
            if all(unlike(use[q], t) for t in rest) and not any(unlike(b[q], t) for t in rest):
                use[q] = b[q]
        if docs and agree is not False and len({**spare, **use}) < 4:    # 그래도 빈 분기 — 판이 달라도 옮겨 간 몫이 안 보일 때만(TOTO 는 반기 결산단신에 표가 없다)
            pile = {**{3 * q: ecs[(fy, q)] for q in (1, 2, 3, 4) if (fy, q) in ecs}, **ca, **cb}
            mix = quarters_of(pile, who=who)
            for q, t in mix.items():
                if q not in spare and q not in use and not (q > 1 and lump(t, pile.get(3 * q - 3), fy, q)) and all(leak({**eq, fy: {**mix, **use}}, fy, q, i) <= LEAK[i] for i in (0, 1)):
                    spare[q] = t
        # 해 중간에 사업부를 옮겨 한 분기가 음수로 나오면(미쓰비시중공업 2024 2분기 — 물류기기가 중단사업으로 빠졌다) 다른 판끼리 뺀 것을 쓴다
        for q in [q for q, t in {**spare, **use}.items() if minus(t, names_)]:
            own_ = {x: ecs[(fy, x)] for x in (q, q - 1) if (fy, x) in ecs}
            sets = [{3 * x: c for x, c in own_.items()}, {m: c for m, c in ca.items() if m not in ("q", "x")}, {m: c for m, c in cb.items() if m not in ("q", "x")}]
            tries = [quarters_of({k: v for k, v in ((3 * q, x.get(3 * q)), (3 * q - 3, y.get(3 * q - 3))) if v}, who=who).get(q) for x in sets for y in (sets if q > 1 else sets[:1])]
            tot = (fin.get(end_of(fy, q)) or {}).get("rev")
            good = [t for t in [a.get(q), b.get(q), e.get(q), *tries] if t and not minus(t, names_)
                    and (t is b.get(q) or not tot or .85 <= sum(v[0] or 0 for v in t.values()) / tot <= 1.4)]      # 다음 해 공시끼리 뺀 것은 총매출과 안 맞아도 옳다(나브테스코 3Q25 — 총매출 쪽이 판을 섞어 뺀 값이다)
            spare.pop(q, None)
            use.pop(q, None)
            if good:
                use[q] = good[0]
        full = {**spare, **use}
        odd = not new and any(id(x) in late and id(y) not in late and max(share(x, set(x) - set(y)), share(y, set(y) - set(x))) > .02 for x in full.values() for y in full.values())
        if new and use is own or odd:                       # 새 기준이 시작되는 자리에 점선 — 다음 해 1분기, 다음 해 공시로만 채운 분기가 끼었으면 오가는 자리마다(포커스시스템즈 2026년 1·2분기)
            row = [(q, id(t) in late and not any(set(t) == set(ya[m]) != set(yb[m]) for m in ya if m in yb)) for q, t in sorted({**spare, **use}.items(), key=lambda x: x[0])]
            for (q, x), (_q, y) in zip([*row, (5, True)], [(0, False), *row]):
                if x != y and (at_ := end_of(fy, q) if q < 5 else end_of(fy + 1, 1)) not in turn:
                    turn[at_] = say(fy + 1) if x else "사업부 기준 바뀜"
                    swing |= {at_} if odd else set()
        for q, t in {**spare, **use}.items():
            end = end_of(fy, q)
            table[end] = t
            gens[end] = sum(p <= 4 * fy + q + (4 if t is b.get(q) else 0) for p in turns)
            if t is a.get(q) or t is b.get(q):
                sure |= {end} if clean_docs else set()      # 결산단신 표는 회사가 적은 계와 맞춰 본 것이다
            elif (fy, q) not in risk:
                fair.add(end)
            gone, tot = ((ca.get("x") or {}).get(3 * q) or [()])[0], (fin.get(end) or {}).get("rev")
            if gone and tot and t is a.get(q):              # 회사 총매출은 판 사업부가 든 앞 누계를 뺀 값이다(레조낙 3Q26 1,950억 엔 — 부문 합 3,251억 엔) — 그만큼 접어 준다
                sold = sum(v[0] or 0 for k, v in (ca.get(3 * q - 3) or ecs.get((fy, q - 1)) or {}).items() if k in gone)
                whole[end] = (.5, 1.1 * (tot + sold) / tot)
            if all(f"{fy}-{x}" in (old or {}) for x in (q, q - 1) if x):
                whole[end] = (.5, 1.5) if "b" in old else (.85, 1.3)      # 옛 글에서 읽은 표도 계와 맞춰 본 것이다(회사마다 맞춘 눈이면 더 믿는다)
    for end, t in strays(docs, col, {endmon, *mon.values()}).items():
        if end not in table and not minus(t, names_):
            table[end] = t
            (sure if clean_docs else fair).add(end)
    if any(inside(fy) for fy in tq):                        # 해 중간에 바꾼 회사 — 기준 번호가 달라지는 첫 분기에 점선
        ends = sorted(gens)
        for x, y in zip(ends, ends[1:]):
            if gens[x] != gens[y] and y not in turn:
                turn[y] = "사업부 기준 바뀜"
    for y in shifted:
        if y - 1 not in tq and y in eq:                     # 결산단신이 있는 해는 위에서 어느 판을 쓸지까지 정했다
            turn.setdefault(when(y, 1), say(y))
    for t, txt in ((old or {}).get("t") or {}).items():
        turn[when(*(int(x) for x in t.split("-")))] = txt
    for y in newly:                                         # 옮겨 간 몫이 작아도 회사가 이익 이름을 바꿨으면 적는다
        if newly.get(y - 1) is None and newly[y] != "부문이익" and say(y) not in turn.values():
            turn[tend(y, 1)] = say(y)
    sums = [([tend(fy, x) for x in range(1, m // 3 + 1)], by[v][m]) for fy, by in sorted(tq.items()) for v in "AB" if v in by for m in (6, 9, 12) if m in by[v]]
    sums += [([when(fy, x) for x in range(1, q + 1)], t) for (fy, q), t in sorted(cum.items()) if q > 1]
    table = rejoin({e: t for e, t in table.items() if e >= FROM}, sums)
    if not table:
        return None, "이익 칸이 없음"
    rev_t = {n: c for c, n in sorted(to_t.items(), key=lambda x: max(at[x[0]]))}              # 한 태그에 이력 둘이 붙었으면 나중까지 쓴 이름
    table = link_years(table, en_names, {**t_label, **{n: t_label.get(n) or en_names[c][0] for n, c in rev_t.items()}}, {n: en_names[c][1] for n, c in rev_t.items() if en_names[c][1]})
    for t in swing:                                         # 이름을 다 잇고 나니 같은 줄들이면 오간 것이 아니다(후타바전자 — 분기마다 영어·일본어 이름)
        x, y = max((e for e in table if e < t), default=None), min((e for e in table if e >= t), default=None)
        if not x or not y or max(share(table[p], set(table[p]) - set(table[q])) for p, q in ((x, y), (y, x))) <= .02:
            turn.pop(t, None)
    table, why = clean(table, fin, basis or (old or {}).get("b"), sure, fair, whole, log)
    table = {e: table[e] for e in run_on(sorted(table))}
    if len(table) < MIN_Q:
        return None, why or "기간이 적음"
    order = sorted({k for t in table.values() for k, v in t.items() if v[1] is not None}, key=lambda k: weight(table, k))
    if len(order) < 2:
        return None, "사업부 하나"
    show, taken = [], set()
    for k in order:
        c = rev_t.get(k, k if isinstance(k, int) else None)
        ja, en = en_names.get(c, ("", "")) if c is not None else ("", "")
        tag = t_label.get(k) if isinstance(k, str) else ""
        tags = [nja(t_label.get(z) or "") for z in order if isinstance(z, str) and z != k]
        if ja and tag and nja(ja) != nja(tag) and nja(ja) in tags and nja(tag) not in tags:
            ja = tag                                        # 이력이 남의 이름을 달아 놓았다(도쿄해상 — 국내 손해보험 줄이 「国内生命保険」)
        nm = ja or (t_label.get(k) if isinstance(k, str) else "") or ("その他" if isinstance(k, str) and OTHER.match(k) else "") or en or str(k)
        nm = KO.get(nm, nm)
        while nm in taken:
            nm += " (2)"
        taken.add(nm)
        show.append(nm)
    ends = sorted(table)
    marks = marks_of(table, ends, turn)
    over = [(e, sum(v[0] or 0 for v in table[e].values()) / fin[e]["rev"]) for e in ends if (fin.get(e) or {}).get("rev")]
    for i in range(3, len(over) - 2):                       # 이력은 부문끼리 주고받은 매출까지, 결산단신 표는 바깥 매출만 — 이익률이 계단처럼 뛴다(NTT·미쓰비시전기 2024-06)
        a, b = [r for _e, r in over[max(0, i - 4):i]], [r for _e, r in over[i:i + 4]]
        if min(a) > 1.04 and max(a) - min(a) < .03 and max(abs(r - 1) for r in b) < .01 and all(e != over[i][0] for e, _t in marks):
            marks = sorted([*marks, [over[i][0], "매출 기준 바뀜"]])
    pts = [[e, 3, [pair(table[e], k)[0] for k in order], [pair(table[e], k)[1] for k in order]] for e in ends]
    return {"names": show, "b": basis or (old or {}).get("b") or guess_basis(table, fin), "cur": "JPY", "pts": pts, "marks": marks}, ""


def pair(t, k):
    v = t.get(k) or (None, None)
    return tuple(None if x is None else float(round(x)) for x in v)


def d_end(d):
    return max(s.split("/")[1] for s in d["s"])


def weight(table, k):
    """줄 차례 — 최근 네 분기 매출이 큰 사업부부터, 그친 사업부는 뒤로."""
    last = sorted(table)[-4:]
    now = sum(table[e].get(k, (0, 0))[0] or 0 for e in last)
    return (not any(k in table[e] for e in last), -now, -sum((t.get(k, (0, 0))[0] or 0) for t in table.values()), str(k))


def wide(rates):
    """[부문 합 ÷ 총매출 | None(그날 끝난 분기가 아니다)] -> [그 회사의 보통 배수에서 벗어난 크기]. 부문끼리 주고받은 매출까지 적거나(세프테니 1.018배) 자리값을
    뺀(조이풀혼다 .968배) 회사는 늘 같은 배수라, 1 에 대 보면 엉뚱한 달이 이긴다. 여섯 분기가 안 되면 그냥 1 에 댄다."""
    got = [r for r in rates if r is not None]
    mid = median(got) if len(got) >= 6 else 1
    mid = mid if .9 <= mid <= 1.35 else 1
    return [1 if r is None else abs(r / mid - 1) for r in rates]


def find_endmon(eq, fin):
    best = None
    for m in (3, 12, 6, 9, 1, 2, 4, 5, 7, 8, 10, 11):
        rates = []
        for fy, qs in eq.items():
            for q, t in qs.items():
                f = (fin.get(fq_end(fy, q, m)) or {}).get("rev")
                s = sum(v[0] or 0 for v in t.values())
                if f and f > 0 and s > 0:
                    rates.append(s / f)
        if len(rates) >= 3:
            c = (median(wide(rates)), -len(rates), m)
            best = min(best, c) if best else c
    return best[2] if best and best[0] <= .05 else None


def year_off(eq, fin, endmon):
    """이력의 해 이름이 「끝나는 해」 에서 몇 해 어긋났나 -> 0 | 1 | -1. 1월 20일 결산 두 곳(다이도·타카쇼)은 시작한 해로 불러 막대가 통째로 한 해 앞에 앉았다 —
    매출이 고른 회사라 10% 검산은 지나갔고, 한 해 뒤에 놓으면 서른 분기가 다 총매출과 똑같다."""
    fit = {}
    for off in (0, 1, -1):
        got = [abs(sum(v[0] or 0 for v in t.values()) / f - 1) < .004 for fy, qs in eq.items() for q, t in qs.items() for f in [(fin.get(fq_end(fy + off, q, endmon)) or {}).get("rev")] if f and f > 0]
        fit[off] = sum(got), len(got)
    best = max(fit, key=lambda o: fit[o][0])
    return best if fit[best][0] >= max(6, .8 * fit[best][1]) and fit[0][0] <= .3 * fit[0][1] else 0


def astray(fin):
    """-> 그날 끝난 분기의 총매출은 없고 한두 달 옆에 있나(그 달에 끝나는 분기가 아니다 — 월드 2020·2021 은 3월 결산인데 2월로 놓여 있었다)."""
    mon = lambda e: int(e[:4]) * 12 + int(e[5:7])                                            # noqa: E731
    has = {mon(e) for e, v in fin.items() if (v.get("rev") or 0) > 0}
    return lambda e: mon(e) not in has and bool(has & {mon(e) + i for i in (-2, -1, 1, 2)})


def end_months(eq, fin, main):
    """결산월을 바꾼 회사(다이후쿠·스미토모중기 3→12월, 닛폰하우스 10→4월)의 {회계연도: 그해 결산월}. 안 바꿨으면 {}.

    한 결산월로 다 놓으면 바꾸기 전(후) 해가 한 분기씩 밀린다 — 매출이 고른 회사는 10% 검산도 지나간다. 분기 합이 다른 달 자리의 총매출과는 1% 안으로 맞고
    `main` 자리와는 3% 넘게 어긋나는 해가 한쪽 끝에 몰려 있을 때만 그쪽 해들을 그 달로 본다(부문 합이 늘 총매출의 95% 인 회사는 어긋난 것이 아니다).
    어긋난 크기는 그 회사의 보통 배수에 대고 잰다(wide — 세프테니 9→12월은 늘 1.018배라 1% 안에 못 들었다)."""
    rate, off = {}, astray(fin)
    for fy, qs in eq.items():
        for m in range(1, 13):
            for q, t in qs.items():
                end, x = fq_end(fy, q, m), sum(v[0] or 0 for v in t.values())
                f = (fin.get(end) or {}).get("rev")
                if x > 0 and (f and f > 0 or not f and off(end)):
                    rate.setdefault(m, {}).setdefault(fy, []).append(x / f if f else None)

    errs = lambda by, fys: wide([r for fy in fys for r in by.get(fy) or ()])                  # noqa: E731
    base = rate.get(main) or {}
    cost = lambda by, fys: sum(min(x, .15) for x in errs(by, fys))                             # noqa: E731
    ys, best = sorted(eq), None
    for m, by in rate.items():
        for i in range(1, len(ys) + 1) if m != main else ():
            for side, keep in ((ys[:i], ys[i:]), (ys[-i:], ys[:-i])):
                a, b = errs(by, side), errs(base, side)
                if len(a) < 2 or len(a) < .7 * len(b) or median(a) > .012 or b and median(b) < .03 or not b and len(a) < 4:
                    continue
                c = (round(cost(by, side) + cost(base, keep), 3), len(side), m, side)
                best = min(best, c) if best else c
    if not best or best[0] > .6 * cost(base, ys):
        return {}
    _c, _n, m, side = best
    return {fy: m for fy in (range(side[0] - 2, side[-1] + 1) if side[0] == ys[0] else range(side[0], side[-1] + 2))}


def sift(eq, ecum, fin, was, main):
    """결산월을 바꾼 해 앞뒤 — 이력은 짧은 결산과 다음 해를 같은 해 이름에 겹쳐 두어 한 표에 두 기간이 섞인다(시코쿠카세이 2023년 1분기: 化学品은 2022년 4~6월,
    建材는 2023년 1~3월). 합이 회사 총매출과 0.2% 안으로 맞는 누계표만 남기고, 맞는 표가 많은 결산월로 그해를 놓는다. 합이 늘 총매출과 같은 회사에서만 본다."""
    rev = lambda fy, q, m: (fin.get(fq_end(fy, q, m)) or {}).get("rev")                       # noqa: E731
    size = lambda t: sum(v[0] or 0 for v in t.values())                                      # noqa: E731
    all_ = [size(t) / f for fy, qs in eq.items() for q, t in qs.items() for f in [rev(fy, q, was.get(fy, main))] if f and f > 0]
    mid = median(all_) if all_ else 1
    if len(all_) < 6 or not mid or median(abs(x / mid - 1) for x in all_) > .0005:
        return was
    off, months_ = astray(fin), {main, *was.values()}
    turn = {y for fy in {*eq, *was} if was.get(fy, main) != was.get(fy + 1, main) for y in (fy, fy + 1)}
    was = dict(was)
    for fy in sorted({y + i for y in turn for i in (-1, 0, 1)} & {*eq, *(t[0] for t in ecum)}):
        def fits(t, qs, m):
            fs = [rev(fy, q, m) for q in qs]
            if all(fs):                                     # 겹쳐 놓인 두 해만 빡빡하게 본다 — 그 앞뒤 해는 다시 낸 매출일 수도 있다
                return abs(size(t) / sum(fs) / mid - 1) <= (.002 * (1 + (len(qs) == 1)) if fy in turn else .012)
            return None if not any(off(fq_end(fy, q, m)) for q, f in zip(qs, fs) if not f) else False
        good = {m: ({q: fits(ecum[(fy, q)], range(1, q + 1), m) for q in (1, 2, 3, 4) if (fy, q) in ecum},
                    {q: fits(t, (q,), m) for q, t in (eq.get(fy) or {}).items()}) for m in months_}
        yes = lambda m, i: sum(x is True for x in good[m][i].values())                         # noqa: E731
        m = max(months_, key=lambda m: (yes(m, 1), yes(m, 0), m == was.get(fy, main), -m))
        was[fy] = m
        for q in (1, 2, 3, 4):
            no = lambda x: x is False or x is None and q == 4 and fy in turn                   # noqa: B023,E731 — 바꾼 해의 마지막 토막은 석 달이 아닐 수 있다(니토리 13개월 결산)
            if (fy, q) in ecum and no(good[m][0][q]):
                del ecum[(fy, q)]
            if q in (eq.get(fy) or {}) and no(good[m][1][q]):
                del eq[fy][q]
    return was


def rejoin(table, sums):
    """한 해 안에서 이름만 바뀐 사업부를 한 줄로. sums = [(그 누계가 덮는 분기 끝날들, 누계표)].

    누계표의 한 줄이 **앞 분기의 딴 이름 줄까지 더한 값**이면(매출·이익 둘 다) 회사 스스로 둘을 한 사업부로 센 것이다 — 빼기(cut)는 그렇게 풀면서
    줄은 둘로 남아 막대가 분기마다 다른 색으로 끊겼다(로고스 시계 1분기 「Watch」 → 반기 「時計用品事業」, 도코가오카 에너지 → GX)."""
    near_ = lambda x, y: x is not None and y is not None and abs(x - y) <= max(3e6, 2e-4 * abs(y))      # noqa: E731
    for ends, big in sums:
        if any(e not in table for e in ends):
            continue
        for n, v in big.items():
            lack = [e for e in ends if n not in table[e]]
            if not v[0] or v[1] is None or not lack:
                continue
            for o in set.intersection(*(set(table[e]) for e in lack)) - set(big):
                pick = [table[e].get(o if e in lack else n) for e in ends]
                if any(n in t and o in t for t in table.values()) or any(o in table[e] for e in ends if e not in lack) \
                        or not all(near_(sum(p[i] or 0 for p in pick), v[i]) for i in (0, 1)):
                    continue
                late = max((n, o), key=lambda k: max((e for e in table if k in table[e]), default=""))
                early = o if late == n else n
                table = {e: {late if k == early else k: x for k, x in t.items()} for e, t in table.items()}
                break
    return table


def link_years(table, en_names, t_label, t_en):
    """해가 바뀌며 끊긴 줄과 새 줄이 **하나씩**이고 이름이 닮았으면 같은 사업부로 잇는다.

    t_en = {태그: 이력의 영어 이름} — 태그는 옛 이름 그대로 두고 속만 바꾼 회사가 있어(다이도메탈) 태그 글자로 견주지 않는다."""
    label = lambda k: en_names.get(k, ("", "")) if isinstance(k, int) else (t_label.get(k, ""), t_en.get(k, k))     # noqa: E731
    ends = sorted(table)
    for a, b in zip(ends, ends[1:]):
        lost = [k for k in table[a] if k not in table[b] and not any(k in table[e] for e in ends if e >= b)]
        new = [k for k in table[b] if k not in table[a] and not any(k in table[e] for e in ends if e <= a)]
        got = sorted(((alike(label(x), label(y)), str(x), x, y) for x in lost for y in new), key=lambda g: (-g[0], g[1]))
        say = lambda e: {label(k): v for k, v in table[e].items()}                          # noqa: E731
        got = [g for g in got if g[0] >= .95 or g[0] >= .6 and kindred({label(g[2])}, {label(g[3])}, say(a), say(b), [label(k) for k in table[a] if k not in table[b]], [label(k) for k in table[b] if k not in table[a]])]
        done = set()
        for s, _n, x, y in got:
            if s < .6 or x in done or y in done:
                continue
            ago = f"{int(b[:4]) - 1}{b[4:]}"
            rs = [table[b][y][0] / table[e][x][0] for e in (a, ago) if (table.get(e) or {}).get(x, (0, 0))[0] and table[b][y][0]]
            said = [nja(label(k)[0]) for k in (x, y)]
            if (s < 1 or all(said) and said[0] != said[1]) and rs and not any((.4 <= r <= 2.5) if s >= .95 else (.6 <= r <= 1.7) for r in rs):      # 영어만 같고 일본어가 다르면 크기도 본다(젠쇼 外食事業 Restaurant Business → レストラン Restaurant)
                continue
            done |= {x, y}
            for e in ends:
                if e <= a and x in table[e]:
                    table[e][y] = table[e].pop(x)
    return table


INVEST = re.compile(r"投資|インキュ|ベンチャ|キャピタル|ファンド|証券|暗号|仮想通貨|Invest|Incubat|Ventur|Capital|Fund|Asset|Crypto|Secur", re.I)


def minus(t, label):
    """매출이 음수로 나온 사업부가 있나(표의 0.5% 넘게) — 기준이 다른 두 누계를 뺐다는 뜻이다(교세라 4Q21 「その他」 −46억 엔).
    평가손이 매출인 투자 사업은 정말 음수다. 손실이 음수 매출보다 더 큰 줄도 진짜다(노무라 2021-03 홀세일 — 아케고스 손실 −1,659억 엔). 이익을 안 적은 줄은 안 그리니 안 본다."""
    size = sum(abs(v[0]) for v in t.values() if v[0])
    return any(v[0] and v[1] and v[0] < -.005 * size and v[1] >= v[0] and not INVEST.search(label(k)) for k, v in t.items())


def run_on(ends):
    """맨 앞에 외따로 선 한두 분기는 뺀다 — 그 뒤로 네 분기 넘게 비었으면 추이가 아니다(미쓰비시중공업 2018-03 하나)."""
    at = [int(e[:4]) * 12 + int(e[5:7]) for e in ends]
    for i in (1, 2):
        if i < len(ends) and at[i] - at[i - 1] > 15:
            return run_on(ends[i:])
    return ends


def unlike(a, b):
    """두 분기의 사업부 묶음이 다른가 — 한쪽에만 있는 사업부의 몫이 5% 를 넘나."""
    return share(a, [k for k in a if k not in b]) > .05 or share(b, [k for k in b if k not in a]) > .05


def moved(a, b):
    """같은 분기의 두 판 — 사업부 사이로 매출의 5%·이익의 10% 넘게 옮겨 갔나."""
    for i, lim in ((0, .05), (1, .10)):
        gap = size = 0
        for q in set(a) & set(b):
            for k in set(a[q]) | set(b[q]):
                x, y = (a[q].get(k) or (0, 0))[i] or 0, (b[q].get(k) or (0, 0))[i] or 0
                gap, size = gap + abs(x - y), size + max(abs(x), abs(y))
        if size and gap / size > lim:
            return True
    return False


def marks_of(table, ends, turn):
    """사업부 기준이 바뀐 첫 분기 — 회사가 옛 분기를 새 기준으로 다시 낸 자리(turn), 또는 없어진 줄과 생긴 줄이 함께 있고 몫이 5% 를 넘을 때.
    네 분기 안에 돌아오는 줄은 없어진 것이 아니다(리솔 재생에너지 — 팔린 분기에만 매출이 선다). 한쪽만 있어도 합이 그만큼 줄거나 늘지 않았으면 다른 줄로
    들어갔거나 다른 줄에서 갈라진 것이다(SWCC FY2019 — 통신·디바이스 두 줄이 전장으로 들어갔다)."""
    begin = {}
    for t, txt in turn.items():                             # 새 기준의 첫 분기가 비어 있으면 그다음에 선 분기로
        e = next((x for x in ends if x >= t), None)
        if e and ends[0] < t:
            begin.setdefault(e, txt)
    turn = begin
    out = [[e, turn[e]] for e in sorted(turn)]
    live = lambda e: {k for k, v in table[e].items() if v[1] is not None}                   # noqa: E731
    size = lambda e, ks=None: sum(v[0] or 0 for k, v in table[e].items() if ks is None or k in ks)          # noqa: E731
    for i, (a, b) in enumerate(zip(ends, ends[1:])):
        lost = live(a).difference(*(live(e) for e in ends[i + 1:i + 5]))
        new = live(b).difference(*(live(e) for e in ends[max(0, i - 3):i + 1]))
        gone, come = size(a, lost), size(b, new)
        kept = gone > .1 * size(a) and size(b) > size(a) - gone / 2 or come > .1 * size(b) and size(b) < size(a) + come / 2
        x, y = share(table[a], lost), share(table[b], new)
        swap = min(share(table[a], live(a) - live(b)), share(table[b], live(b) - live(a)))      # 없어진 줄과 생긴 줄이 함께 크면 네 분기 안에 돌아와도 기준이 오간 것이다(이토추에넥스 2025-12)
        if b not in turn and (lost and new and (max(x, y) > .05 or min(x, y) > .02) or (lost or new) and kept or swap > .05):
            out.append([b, "사업부 기준 바뀜"])
    return sorted(out)


def guess_basis(table, fin):
    """결산단신 태그가 없는 회사의 이익 종류 — 합이 회사 영업이익을 따라가면 영업이익. 못 가리면 부문이익이라고만 적는다."""
    got = {"opi": [], "ni": []}
    for e, t in table.items():
        s = sum(v[1] or 0 for v in t.values())
        for k in got:
            x = (fin.get(e) or {}).get(k)
            if x:
                got[k].append(abs(s - x) / max(abs(x), abs(s)))
    if len(got["opi"]) >= 4 and median(got["opi"]) <= .35 and (not got["ni"] or median(got["opi"]) < median(got["ni"])):
        return "영업이익"
    return "부문이익"


def lacking(ecum, fin, when):
    """이력의 누계표 가운데 사업부 줄 하나가 통째로 빠진 것 -> {(해, 분기)}. 연간 표에는 있는 줄이 석 달·반년·아홉 달 표에 없고, 합도 회사 매출보다 꼭 그 몫만큼 모자란다
    (사이버에이전트 2018~2021년 — 해마다 이백억 엔씩 잃던 미디어 줄이 분기 표에 없어 광고·게임만 선 막대가 됐다. 극동개발 주차, 가나데비아 탈탄소)."""
    out = set()

    def rate(fy, q):
        f = [(fin.get(when(fy, x)) or {}).get("rev") for x in range(1, q + 1)]
        return sum(v[0] or 0 for v in ecum[(fy, q)].values()) / sum(f) if all(f) and sum(f) > 0 else None
    for fy, q in ecum:
        base = (fy, 4) if q < 4 else (fy, 3)
        if base not in ecum:
            continue
        full, r, r0 = ecum[base], rate(fy, q), rate(*base)
        gone = [k for k in full if k not in ecum[(fy, q)]]
        if not gone or not r or not r0 or r0 > 1.03:       # 회사 매출을 넘는 연간 표의 줄은 작은 계다(가오 「컨슈머 프로덕츠」 · GS유아사 「자동차 전지」)
            continue
        w, o = (sum(abs(full[k][i] or 0) for k in gone) / (sum(abs(v[i] or 0) for v in full.values()) or 1) for i in (0, 1))
        if (w > .02 or w > .01 and o > .2) and abs(r0 - r - w * r0) < .35 * w:
            out.add((fy, q))
    return out


def holes(table, part):
    """앞뒤 분기에는 있는 사업부 줄이 그 분기에만 비었는데 합이 꼭 그만큼 어긋난 분기 -> {끝날: 까닭}. 총매출과 1할까지는 어긋나도 두기 때문에 따로 본다.

    모자라면 표가 줄을 빠뜨린 것이고(이력이 NTT 지역통신·동양수산 「그 외」 를 석 달 표에서 놓쳤다), 앞 석 달들의 누계만큼 남으면 연간 표만
    사업부를 다시 나눈 것이다 — 그 누계가 다른 줄의 결산 분기에 얹힌다(반다이남코 4Q22 — 크리에이션 143억 엔이 영상음악에 들어갔다)."""
    rev = {e: {k: v[0] or 0 for k, v in t.items() if v[0] or v[1]} for e, t in table.items() if e in part}
    es, out = sorted(rev), {}
    big = lambda e, k: abs(table[e][k][1] or 0) / (sum(abs(v[1] or 0) for v in table[e].values()) or 1)                # noqa: E731 — 이익에서 차지하는 몫
    for i, e in enumerate(es[1:], 1):
        mine, tot = rev[e], sum(rev[e].values()) / part[e]
        gone = {k: v for k, v in rev[es[i - 1]].items() if k not in mine}
        if not gone or len(run_on([es[i - 1], e])) < 2:     # 앞 분기가 한 해 넘게 떨어져 있다
            continue
        ref = part[es[i - 1]]
        for j in range(max(0, i - 3), i):                   # 남는다 — 그 해 앞 분기들의 합만큼
            past = sum(rev[x].get(k, 0) for x in es[j:i] for k in gone)
            if past > .01 * tot and abs((part[e] - 1) * tot - past) <= max(.03 * past, 2e6) and abs(ref - 1) < .01:
                out[e] = f"연간 표만 나눔이 다름 {part[e]:.2f}"
        back = next((x for x in es[i + 1:i + 6] if all(k in rev[x] for k in gone)), None)
        if back and set(mine) <= set(rev[es[i - 1]]) | set(rev[back]) and abs(part[back] - ref) < .06:
            lack = sum(rev[es[i - 1]][k] / sum(rev[es[i - 1]].values()) + rev[back][k] / sum(rev[back].values()) for k in gone) / 2 * ref
            if lack > .05 or lack > .01 and sum(big(x, k) for x in (es[i - 1], back) for k in gone) > .2:
                out.update({x: f"빈 줄 {lack:.0%}" for x in es[i:es.index(back)] if abs((ref + part[back]) / 2 - part[x] - lack) <= .4 * lack})
    return out


def clean(table, fin, basis, sure=(), fair=(), whole={}, log=None):
    """의심스러운 분기를 뺀다 -> (표, 까닭). 이익은 합 검산이 매출처럼 딱 떨어지지 않아 세 겹으로 본다."""
    say = (lambda e, w: log.append((e, w))) if log is not None else (lambda e, w: None)
    out = {}
    for e, t in table.items():
        t = {k: v for k, v in t.items() if v[0] or v[1]}      # 매출도 이익도 0 — 그친 사업부의 빈 줄
        if not any(v[1] for v in t.values()):
            say(e, "이익이 0 뿐")
            continue
        out[e] = t
    # 내내 0 인 줄 = 이익을 안 적은 사업부
    for k in {k for t in out.values() for k in t}:
        if not any((t.get(k) or (0, 0))[1] for t in out.values()):
            for t in out.values():
                if k in t:
                    t[k] = (t[k][0], None)
    # 매출 없는 줄 하나만 남은 분기 — 이력이 큰 줄을 다 놓친 표다(프리비트 2021~2023년 석 달 표는 「그 외 −4백만 엔」 뿐이었다)
    for e, t in list(out.items()):
        if len(t) < 2 and not any(v[0] for v in t.values()) and any(len(x) > 1 for x in out.values()):
            say(e, "매출 없는 줄 하나뿐")
            del out[e]
    # 매출은 있는데 이익이 빈 사업부가 큰 분기 — 사업부가 빠진 막대를 세우지 않는다(이력은 회사 고유 부문의 이익을 자주 못 담았다: 소지쯔)
    for e, t in list(out.items()):
        size = sum(abs(v[0] or 0) for v in t.values())
        lack = sum(abs(v[0] or 0) for v in t.values() if v[1] is None)
        if size and lack / size > .05:
            say(e, f"이익이 빈 사업부 {lack / size:.0%}")
            del out[e]
    # ① 매출 합 — 매출 그림이 버린 칸은 이익도 버린다. 부문끼리 주고받은 매출까지 적는 회사(라쿠텐·리코 1.1~1.25배)는 **늘 같은 배수**라 둔다
    part = {e: sum(v[0] or 0 for v in t.values()) / f for e, t in out.items() for f in [(fin.get(e) or {}).get("rev")] if f and f > 0}
    part = {e: r for e, r in sorted(part.items()) if r > 0}
    es = list(part)
    for i, e in enumerate(es):
        r, side = part[e], [part[x] for x in es[max(0, i - 3):i] + es[i + 1:i + 4]]
        steady = 1.10 < r <= 1.35 and sum(abs(r - x) <= .06 for x in side) >= 3
        if abs(r - 1) > .10 and not steady and not (e in sure and .5 <= r <= 1.5) and not (e in whole and whole[e][0] <= r <= whole[e][1]):
            say(e, f"매출 합 {r:.2f}")
            del out[e]
    for e, w in holes(table, part).items():
        if e in out and e not in whole:
            say(e, w)
            del out[e]
    # ② 본사 비용(이익 합 − 회사 이익)이 다른 분기와 동떨어진 칸
    aim = "ni" if basis in ("순이익", "조정 순이익") else "opi"
    res = {e: min((sum(v[1] or 0 for v in t.values()) - fin[e][k] for k in {aim, "opi"} if fin[e].get(k) is not None), key=abs)       # 순이익으로 바꾸기 전의 해는 영업이익이다(인펙스 2022년까지)
           for e, t in out.items() if (fin.get(e) or {}).get(aim) is not None}
    if len(res) >= 6 and basis not in ("매출총이익", "공헌이익"):
        mid = median(res.values())
        mad = median(abs(r - mid) for r in res.values())
        size = median(max(abs(sum(v[1] or 0 for v in out[e].values())), abs(fin[e][aim])) for e in res)
        total = {e: sum(v[1] or 0 for v in out[e].values()) for e in res}
        ends = sorted(res)
        for i, e in enumerate(ends):
            if e in sure or e in whole and whole[e][0] == .5 or abs(res[e] - mid) <= max(8 * mad, .6 * size):
                continue
            if abs(res[e]) <= max(2e6, .03 * size):        # 부문 합이 회사 이익과 똑같다 — 본사 비용을 부문에 다 나눠 실은 해다(다이호공업 2025년~)
                continue
            # 회사 이익만 튀고 사업부 합은 여느 분기 같으면 진짜 일회성이다(JT 2024-12 캐나다 충당금) — 사업부 쪽이 튄 칸만 뺀다
            side = [total[x] for x in ends[max(0, i - 4):i] + ends[i + 1:i + 5]]
            if e in fair and side and abs(total[e] - median(side)) < .5 * abs(res[e] - mid):
                continue
            say(e, f"본사 비용이 튐 {res[e] / 1e9:.1f} (보통 {mid / 1e9:.1f}±{mad / 1e9:.1f}, 크기 {size / 1e9:.1f})")
            del out[e]
    return out, "검산에 걸림" if len(out) < MIN_Q <= len(table) else ""


# ── 읽기 ────────────────────────────────────────────────────────────
def _json(name, *path):
    try:
        d = json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    for p in path:
        d = d.get(p) or {}
    return d


def totals(FIN=None):
    """회사 전체 {종목: {월말: {"rev","opi","ni"}}}. build.FIN 을 안 넘기면 파일에서(손으로 고친 값은 빠진다)."""
    out = {}
    if not FIN:
        from scrape_fin_intl import stocks_of                   # 그날 바뀐 회사는 작은 파일에 따로 있다
    src = [FIN] if FIN else [stocks_of(HERE / "data" / "financials_intl.json"), _json("financials_jp.json", "stocks")]
    for s in src:
        for k, r in s.items():
            if k.startswith("jp:"):
                for p in r.get("points") or []:
                    out.setdefault(k, {})[snap(p["end"])] = p
    return out


def records(FIN=None, only=None, why=None, logs=None):
    hist = _json("segments_jp_hist.json", "stocks")
    back = _json("segop_jp.json")
    docs, ann, old = (back.get(k) or {} for k in ("stocks", "ann", "old"))
    for k, box in _json("segments_jp.json", "op").items():
        mine = docs.setdefault(k, {})
        for e, d in box.items():
            if e not in mine or (d.get("d") or "") >= (mine[e].get("d") or ""):
                mine[e] = d
    fin, out = totals(FIN), {}
    for k in sorted(set(hist) | set(docs) | set(old)):
        if only and k not in only:
            continue
        log = None if logs is None else logs.setdefault(k, [])
        r, no = one(hist.get(k), docs.get(k) or {}, fin.get(k) or {}, log, ann.get(k) or {}, old.get(k))
        if r:
            out[k] = r
        elif why is not None:
            why[k] = no
    return out
