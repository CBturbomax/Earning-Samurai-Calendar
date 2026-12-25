#!/usr/bin/env python3
"""연간 지역 매출(일본·홍콩) — 분기·반기 공시에는 지역을 안 적고 **결산 서류에만** 적는 회사용(회원님 12/25: "일본이랑 홍콩 남은 빈칸도 마저").
미국 것은 scrape_geo_year.py 이고, 그리는 규칙(연간 막대)도 거기 것을 같이 쓴다.

    data/geo_year_asia.json  {"stocks": {"jp:8001": {"cur": "JPY", "y": {"2026-03-31": {"tot": 회사 매출, "v": {회사가 적은 지역 이름: 값}, "src": 서류}}}},
                              "seen": {주소: 읽은 날}}

읽는 곳
  일본  유가증권보고서(有価証券報告書)의 「地域ごとの情報」 — 결산단신에는 없고 여기에만 있는 회사가 많다(이토추·브리지스톤·양품계획).
        결산단신 연간분에 적는 회사는 결산단신에서.
  홍콩  본결산 공고(Annual Results)의 Geographical information

**표의 합이 그 해 회사 매출과 반올림만큼만 다를 때만 담는다**(`best`). 이름은 회사가 적은 그대로 담고 한글은 build.py 가 `ko` 로 붙인다 —
못 옮기는 이름이 하나라도 있으면 그 회사는 안 그린다.
"본국 매출이 90%를 넘어 적지 않는다"는 회사(니토리·NTT데이터 계열 등 열에 여섯)는 원래 숫자가 없다.

    python scrape_geo_asia.py                 # 결산이 새로 난 회사만
    python scrape_geo_asia.py --read jp 글.txt 2026-03-31 14823087e6 [작년 매출]   # 글 하나를 읽어 찍는다
"""
import itertools
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "geo_year_asia.json"
PER_RUN = 4                                                # 한 번에 EDINET DB 에 묻는 회사 수(두 시간마다 → 하루 48)
SECS = int(os.environ.get("GEOASIA_SECS", "420"))

# ── 표 읽기 ─────────────────────────────────────────────────────────
JP=re.compile(r'日本|国内|本邦|海外|米|欧|アジア|亜|中国|中華|台湾|香港|韓国|英国|ドイツ|独国|フランス|イタリア|オランダ|ロシア|インド|タイ|ベトナム|フィリピン|マレーシア|シンガポール|豪州|オーストラリア|オセアニア|大洋州|アフリカ|中東|中近東|ブラジル|メキシコ|カナダ|アメリカ|ヨーロッパ|中南米|南米|北中米|EMEA|APAC|ＥＭＥＡ|ASEAN|ＡＳＥＡＮ|東南アジア|その他|他の地域|スペイン|ベルギー|スイス|トルコ|ポーランド|チェコ|サウジ|UAE|ＵＡＥ|ミャンマー|カンボジア|バングラデシュ')
EN=re.compile(r'(?i)\b(prc|china|mainland|hong ?kong|macau|macao|taiwan|asia|asian|europe|european|america|americas|usa|u\.?s\.?a?|united states|united kingdom|uk|overseas?|domestic|international|japan|korea|singapore|malaysia|thailand|vietnam|indonesia|philippines|india|australia|oceania|africa|middle east|canada|germany|france|italy|netherlands|spain|russia|turkey|brazil|mexico|emea|apac|other countr|other region|other area|other location|other jurisdiction|others|other|rest of|elsewhere|outside|cambodia|myanmar|laos|bangladesh|pakistan|kazakhstan|new zealand|switzerland|sweden|denmark|poland|belgium|ireland|israel|uae|emirates|saudi|gcc|cis|latin|south|north|east|west|eastern|western|southern|northern|central|pacific|regions?|countries|province|beijing|shanghai|guangdong|chile|peru|argentina|mongolia|zambia|nigeria|congo|egypt|qatar|dubai|sri lanka|nepal)\b')
CN=re.compile(r'中国|中國|境内|境內|境外|国内|國內|国外|海外|香港|澳门|澳門|台湾|台灣|亚洲|亞洲|欧洲|歐洲|美洲|北美|南美|美国|美國|非洲|大洋洲|澳洲|中东|中東|日本|韩国|韓國|印度|越南|泰国|东南亚|東南亞|其他|华东|华南|华北|华中|西南|西北|东北')
TOT=re.compile(r'^(合計|計|総計|連結|連結計|連結売上高|売上高合計|小計|total|sub-?total|合计|總計|总计|小计).{0,14}$|^total\b|合計$|^計',re.I)
BAD=re.compile(r'(?i)deposit|profit|loss|tax|expense|cost|asset|liabilit|receivable|payable|inventor|loan|bond|equity|dollar|currency|subsidiar|limited|ltd|company|interest|plant|property|stores?\b|number|employees|customer [a-z]\b|費|損|益|資産|負債|為替|円|株|店|名\b|社$|会社|remunerat|duration|manufactur|trading|firm|US\$|RMB|director|share|台数|人員|受注|利息|税')
NUM=re.compile(r'(?<![\w.])[△▲(（−-]?\s?\d{1,3}(?:,\d{3})+(?:\.\d+)?[)）]?|(?<![\w.,/])[△▲(（−-]?\d+(?:\.\d+)?[)）]?(?![\w%％/.,年月期])|(?<=\s)[-–—－―−](?=\s|$)')
def val(t):
    t=t.strip()
    if re.fullmatch(r'[-–—－―−]',t): return 0.0
    neg=t[0] in '△▲(（-−'; x=float(re.sub(r'[^\d.]','',t) or 0); return -x if neg else x
def nums(l): return [(m.start(),m.end(),val(m[0])) for m in NUM.finditer(l)]
def best(items,want,seen,m):
    """합이 want 와 반올림만큼만 다른 묶음. 한두 줄을 빼는 것(안에 든 나라)은 표에 합계 칸이 있어 그 값이 want 일 때만."""
    n=len(items); tol=max(n*1.1,0 if seen else min(4.4e6/m,abs(want)*2e-4)) if want>200 else abs(want)*.002      # 반올림만큼만 — 넉넉히 주면 비슷한 이웃 해가 섞인다
    for k in range(0,min(3,n-1) if seen else 1):
        hit=[]
        for out in itertools.combinations(range(n),k):
            sub=[x for j,x in enumerate(items) if j not in out]
            if len(sub)>=2 and len({a for a,_ in sub})==len(sub) and sum(1 for _,v in sub if v)>=2 and abs(sum(v for _,v in sub)-want)<=tol: hit.append(sub)
        if len(hit)==1: return hit[0]
        if hit: return None
    return None
def clean(s): return re.sub(r'(?<=[^\x00-\xff])\s+(?=[^\x00-\xff])','',re.sub(r'\s+',' ',re.sub(r'[（(]\s*(?:注|note)[^)）]*[)）]|[.．…·]{3,}|＊|\*','',s,flags=re.I))).strip(' :：-–—−|　')
PAGE=re.compile(r'^\s*(\d+/\d+|EDINET提出書類|\S+[(（]E\d{5}[)）]|有価証券報告書|訂正有価証券報告書|=+)\s*$')
def named(keep,grp,ctr):
    """칸 이름 — 버린 조각(grp)이 모두 묶음 머리(米州 아래 米国·その他)일 때만."""
    nc=len(keep); names=[u[2] for u in keep]; real=[]
    for g in grp:
        q=min(range(nc),key=lambda q:abs(ctr(keep[q])-ctr(g)))
        if keep[q][3]>g[3] and (re.search(r'[・、の/／]$',g[2]) or keep[q][2][0] in '（('): names[q]=g[2]+names[q]
        else: real.append(g)
    for g in real:
        low=[u for u in keep if u[3]>g[3] and not TOT.match(clean(u[2]))]
        if not low: return None
        yy=min(low,key=lambda u:(abs(ctr(u)-ctr(g))))
        ch=[q for q,u in enumerate(keep) if u[3]<=yy[4] and u[4]>=yy[3] and u[3]>g[3] and not TOT.match(clean(u[2])) and min(real,key=lambda h:abs(ctr(h)-ctr(u)))[2:4]==g[2:4]]
        if len(ch)<2 or ch!=list(range(ch[0],ch[-1]+1)) or not ctr(keep[ch[0]])-2<=ctr(g)<=ctr(keep[ch[-1]])+2: return None
        for q in ch:
            if re.match(r'その他$',names[q]): names[q]=clean(g[2])+'その他'
    return None if any(abs(ctr(x)-ctr(y))<1.5 for x,y in zip(keep,keep[1:])) else names
def scan(txt,cand,src,out,mk):
    RG=(lambda s:JP.search(s) or re.sub(r'\s','',s) in _J) if mk=='jp' else (lambda s:EN.search(s) or CN.search(s))
    MUL=(1,1e3,1e6) if mk!='jp' else (1e6,1e3,1)
    L=[l for l in txt.split('\n') if not PAGE.match(l)]
    def put(items,tot_hint,how,at,mid=False):
        s=[(a,v) for a,v in items if v is not None and v>=0]
        if len(s)<2: return
        t=tot_hint if tot_hint is not None else sum(v for _,v in s)
        for m in MUL:
            for (e,mo),R in sorted(cand.items(),key=lambda c:abs(c[1]/m-t)):      # 가장 가까운 해부터
                own=tot_hint is not None and abs(tot_hint-R/m)<=max(1.1,R/m*(2e-4 if mid else 5e-3))      # 표의 합계 칸이 그 해 매출이면(회계기준 차이 0.5% 까지) 합계 칸에 맞춘다
                b=best(s,tot_hint if own else R/m,own,m)
                if b:
                    o=out.setdefault(f'{e}/{mo}',[]); o.append({'v':{a:v*m for a,v in b},'tot':R,'src':src,'how':how,'at':at,'loose':own and abs(tot_hint-R/m)>max(1.1,R/m*2e-4),'gap':(lambda d:0 if d<=len(b)*1.1 else d*m)(abs(sum(v for _,v in b)-R/m)),'all':len(b)==len(s)}); o.sort(key=lambda x:(x['gap'],-len(x['v']))); return True
    # 세로
    j=0
    while j<len(L):
        l=L[j]; N=nums(l); nm=clean(l[:N[0][0]]) if N else ''
        if not N or not nm or len(nm)>60 or not RG(nm) or BAD.search(nm) or TOT.match(nm): j+=1; continue
        rows=[]; k=j; miss=0; pend=''
        while k<len(L) and miss<4 and len(rows)<24:
            N=nums(L[k]); nm=clean(L[k][:N[0][0]]) if N else ''
            if nm.count(')')>nm.count('(') or nm[:1]=='(' or nm=='Administrative Region':        # 이름이 윗줄에서 이어진다
                for b in (1,2):
                    if k-b<0 or nums(L[k-b]) or not L[k-b].strip(): break
                    nm=clean(L[k-b].strip()+' '+nm)
                    if nm.count(')')<=nm.count('(') and nm[:1]!='(' and nm!='Administrative Region': break
            if not N and re.match(r'\s*(total|合計|合计|總計|总计)?\s*$',L[k],re.I): miss+=1; k+=1; continue
            if N and not nm and rows: rows.append(('=',N)); break
            if N and nm and len(nm)<=70 and not BAD.search(nm):
                if TOT.match(nm): rows.append(('=',N)); break
                if RG(nm): rows.append((nm,N)); miss=0
                else: break
            elif N and not nm: break
            elif L[k].strip(): miss+=2 if not RG(L[k]) else 1
            else: miss+=1
            k+=1
        reg=[r for r in rows if r[0]!='=']
        nx=next((x for x in L[k+1:k+4] if x.strip()),''); nn=nums(nx); nx=clean(nx[:nn[0][0]]) if nn else ''
        mid=bool(rows and rows[-1][0]=='=' and nx and not BAD.search(nx) and (RG(nx) or TOT.match(nx)))      # 소계 아래에 지역 줄이 더 있다
        if len(reg)>=2:
            W=max(len(r[1]) for r in reg)
            same=len({len(r[1]) for r in rows})==1       # 줄마다 칸 수가 같으면 차례로 — 쪽이 갈리면 글자 자리가 어긋난다
            for c in range(min(W,8)):        # 오른쪽 끝 맞춤 열: 가장 긴 줄의 칸을 기준으로
                ref=max(reg,key=lambda r:len(r[1]))[1][c][1]
                it=[]
                for nm,N in reg:
                    z=N[c] if same else min(N,key=lambda x:abs(x[1]-ref)); it.append((nm,z[2] if same or abs(z[1]-ref)<=5 else None))
                tv=None
                for nm,N in rows:
                    if nm=='=':
                        z=N[c] if same else min(N,key=lambda x:abs(x[1]-ref)); tv=z[2] if same or abs(z[1]-ref)<=5 else None
                put(it,tv,'세로',j,mid)
        j=max(k,j+1)
    # 가로 — 머리글 여러 줄·묶음 머리(米州 아래 米国·その他)
    wd=lambda s:sum(2 if ord(ch)>0x2e80 else 1 for ch in s)
    for j,l0 in enumerate(L):
        if sum(ch.isdigit() for ch in l0)<3: continue
        l=l0
        if '年' in l0: l=re.sub(r'[（(]?[ 　]?[自至]?[ 　]{0,8}\d{4}\s*年\s*\d+\s*月\s*\d+\s*日\s*[)）]?',lambda m:' '*wd(m[0]),l0)
        N=nums(l)
        if len(N)<3 or not re.fullmatch(r'[ 　\t]*(外部顧客(への|に対する|からの))?(売上高|売上収益|営業収益|収益|売上)?(?:(?:Total |Segment |External |Group )?(?:[Rr]evenues?|[Ss]ales|[Tt]urnover)(?: from (?:external|contracts with) customers| to external customers)?)?[ 　\t円千百万（）()・]*',re.sub(NUM,'',l)): continue
        T=[]; k=j-1; got=0
        while k>=0 and j-k<=12 and got<6:
            t=L[k]
            if t.strip() and not re.match(r'\s*(前|当)連結会計年度|\s*[（(]?[自至]\s*\d{4}',t):
                if re.fullmatch(r'[\s　]*([（(]?(百万円|千円)[)）]?[\s　]*)+',t): k-=1; continue
                t=re.sub(r'([合総])([ 　]+)(計)(?![^ 　])',lambda m:' '*(len(m[2])//2)+m[1]+m[3]+' '*(len(m[2])-len(m[2])//2),t)
                t=re.sub(r'([日米欧合中北英台韓豪])([ 　]{1,12})([本州計国米湾])(?![^ 　])',lambda m:' '*(len(m[2])//2)+m[1]+m[3]+' '*(len(m[2])-len(m[2])//2),t)
                if re.search(r'単位|売上高\s*$|収益\s*$|情報|[。]|RMB|HK\$|US\$|年度',t): break
                if nums(t) and not RG(t): break
                T.append([[wd(t[:m.start()]),wd(t[:m.end()]),m[0]] for m in re.finditer(r'[^\s　]+(?:[ ][^\s　]+)*',t)]); got+=1
            k-=1
        if not T: continue
        T.reverse()
        tok=[]   # [왼,오른,이름,첫 줄,끝 줄] — 위아래로 겹치는 조각은 한 이름
        for y,row in enumerate(T):
            for a,b,t in row:
                up=[u for u in tok if (u[4]==y-1 or u[4]==y-2 and re.match(r'[（(]|地域|諸国|以外',t)) and min(b,u[1])-max(a,u[0])>=.6*min(b-a,u[1]-u[0])]
                # 윗줄 하나 아래에 둘이 걸리면 묶음 머리라 합치지 않는다
                if len(up)==1 and sum(1 for a2,b2,_ in row if min(b2,up[0][1])-max(a2,up[0][0])>0)==1 and (re.search(r'([・、の/／]|及び|および|その他|以外)$',up[0][2]) and not (up[0][2]=='その他' and RG(t)) or re.match(r'[（(・、]|地域|諸国|以外|各国|州|洋',t) or not RG(t) or not RG(up[0][2])):
                    u=up[0]; u[0]=min(a,u[0]); u[1]=max(b,u[1]); u[2]+=t; u[4]=y
                else: tok.append([a,b,t,y,y])
        tok.sort(key=lambda u:(u[0]+u[1])/2)
        vs=[(wd(l[:a]),wd(l[:b]),v) for a,b,v in N]; nc=len(vs); nt=len(tok)
        if nt<nc or nt-nc>4: continue
        cen=[(a+b)/2 for a,b,_ in vs]; bw=None
        ctr=lambda u:(u[0]+u[1])/2
        ways=[]
        for drop in itertools.combinations(range(nt),nt-nc):
            if any(tok[q][3]>=max(u[4] for u in tok) for q in drop): continue
            keep=[u for q,u in enumerate(tok) if q not in drop]; off=[ctr(u)-c for u,c in zip(keep,cen)]; mid=sorted(off)[len(off)//2]
            ways.append((sum(abs(o-mid) for o in off),drop))
        names=None
        for _,drop in sorted(ways):              # 숫자와 가장 잘 맞는 자리부터, 묶음 머리가 제 아래 칸을 덮는 첫 배치
            keep=[u for q,u in enumerate(tok) if q not in drop]
            names=named(keep,[tok[q] for q in drop],ctr)
            if names: break
        if not names: continue
        it=[(clean(x),v) for x,(_,_,v) in zip(names,vs)]
        reg=[(x,v) for x,v in it if not TOT.match(x)]
        if len(reg)<2 or not all(RG(x) and not BAD.search(x) for x,_ in reg): continue
        put(reg,next((v for x,v in reversed(it) if TOT.match(x)),None),'가로',j)
    # 합계가 매출과 살짝 다른 표(회계기준 차이)는 올해·작년 두 칸이 나란히 맞을 때만 — 보험료 표가 우연히 매출과 비슷했다(인민재산보험)
    hits=[(k,h['at']) for k,v in out.items() for h in v]
    for k in list(out):
        out[k]=[h for h in out[k] if not h['loose'] or any(q!=k and q[-3:]==k[-3:] and abs(a-h['at'])<=14 for q,a in hits)]
        if not out[k]: del out[k]

# 표 없이 비중만 적는 홍콩 회사(자금광업 「63% (2024: 72%) of the Group's operating income was derived from customers in Mainland China」)
PCT = re.compile(r"(\d\d(?:\.\d+)?)% ?\((?:20(\d\d)): (?:approximately |about |over )?(\d\d(?:\.\d+)?)%\) of the Group.{1,2}s? ?(?:operating income|operating revenue|revenue) (?:was|were|is)[ \d%]{0,12} (?:derived|generated) from "
                 r"(?:sales to )?(?:external )?customers (?:based |located )?(?:in|of) (?:the )?(Mainland China|Chinese Mainland|Chinese mainland|PRC)\b(?! \()")


def share(txt, cand, src, out):
    """비중 × 그 해 회사 매출 → 본토·해외 두 줄. 95% 넘으면 사실상 한 나라라 담지 않는다."""
    m = PCT.search(re.sub(r"\s+", " ", txt))
    ends = sorted((e for e, mo in cand if mo == 12), reverse=True)
    if not m or not ends or int(ends[0][:4]) != 2001 + int(m[2]):
        return
    for e, p in zip(ends, (float(m[1]), float(m[3]))):
        if int(e[:4]) == int(ends[0][:4]) - (e != ends[0]) and p <= 95:
            t = cand[(e, 12)]
            out.setdefault(f"{e}/12", []).append({"v": {m[4]: t * p / 100, "Overseas": t * (100 - p) / 100}, "tot": t, "src": src, "pct": 1})


# ── 한글 이름 ───────────────────────────────────────────────────────
_J = {"U.S.": "미국", "U.K.": "영국", "日本": "일본", "国内": "일본", "本邦": "일본", "日本国内": "일본", "海外": "해외", "日本以外": "해외", "その他": "기타", "その他の地域": "기타 지역", "その他地域": "기타 지역",
      "その他の国又は地域": "기타 지역", "その他の国": "기타 지역", "その他の国・地域": "기타 지역", "その他海外": "기타 해외", "その他の海外": "기타 해외", "アジア": "아시아", "中国": "중국", "欧州": "유럽",
      "ヨーロッパ": "유럽", "欧州全域": "유럽", "北欧": "북유럽", "西欧": "서유럽", "東欧": "동유럽", "北米": "북미", "北アメリカ": "북미", "米国": "미국", "アメリカ": "미국", "アメリカ合衆国": "미국", "米州": "미주",
      "北中米": "북중미", "中米": "중미", "中央アメリカ": "중미", "南米": "남미", "中南米": "중남미", "北南米": "북남미", "欧米": "구미", "欧米等": "구미", "欧米他": "구미", "台湾": "대만", "中華民國": "대만", "中華圏": "중화권",
      "グレーターチャイナ": "중화권", "香港": "홍콩", "中国大陸": "중국 본토", "中国本土": "중국 본토", "韓国": "한국", "大韓民国": "한국", "タイ": "태국", "タイ国": "태국", "タイ王国": "태국", "ベトナム": "베트남", "インド": "인도",
      "インドネシア": "인도네시아", "フィリピン": "필리핀", "マレーシア": "말레이시아", "シンガポール": "싱가포르", "カンボジア": "캄보디아", "ミャンマー": "미얀마", "バングラデシュ": "방글라데시", "スリランカ": "스리랑카", "ラオス": "라오스", "パキスタン": "파키스탄", "モンゴル": "몽골",
      "ドイツ": "독일", "英国": "영국", "イギリス": "영국", "フランス": "프랑스", "イタリア": "이탈리아", "スペイン": "스페인", "オランダ": "네덜란드", "ベルギー": "벨기에", "スイス": "스위스", "スウェーデン": "스웨덴", "デンマーク": "덴마크", "アイルランド": "아일랜드", "ポーランド": "폴란드",
      "チェコ": "체코", "ハンガリー": "헝가리", "オーストリア": "오스트리아", "フィンランド": "핀란드", "ノルウェー": "노르웨이", "ポルトガル": "포르투갈", "ロシア": "러시아", "トルコ": "튀르키예", "カナダ": "캐나다", "メキシコ": "멕시코", "ブラジル": "브라질", "チリ": "칠레", "ペルー": "페루", "アルゼンチン": "아르헨티나",
      "オーストラリア": "호주", "豪州": "호주", "ニュージーランド": "뉴질랜드", "オセアニア": "오세아니아", "大洋州": "오세아니아", "アフリカ": "아프리카", "西アフリカ": "서아프리카", "南アフリカ": "남아공", "エジプト": "이집트", "中東": "중동", "中近東": "중동", "サウジアラビア": "사우디아라비아", "UAE": "UAE", "アラブ首長国連邦": "UAE", "イスラエル": "이스라엘", "カタール": "카타르",
      "東南アジア": "동남아", "東アジア": "동아시아", "北東アジア": "동북아시아", "南アジア": "남아시아", "西アジア": "서아시아", "極東": "극동", "アジア大洋州": "아시아·오세아니아", "アジアパシフィック": "아시아·태평양", "アジア太平洋": "아시아·태평양", "東": "동아시아", "環太平洋": "환태평양",
      "東南・南アジア": "동남아·남아시아", "ASEAN": "아세안", "アセアン": "아세안", "EMEA": "유럽·중동·아프리카", "APAC": "아시아·태평양", "CIS": "CIS", "NIS諸国": "CIS", "欧阿中東CIS": "유럽·중동·아프리카·CIS", "中東アフリカ": "중동·아프리카", "ユーラシア": "유라시아",
      "EMEA(ヨーロッパ、中東、アフリカ地域)": "유럽·중동·아프리카", "ユーラシア(欧州・NIS諸国)": "유럽·CIS", "その他の北米、欧州等": "기타(북미·유럽 등)",
      "東日本": "동일본", "西日本": "서일본", "中日本": "중일본", "関東": "간토", "関西": "간사이", "中部": "주부", "東海": "도카이", "九州": "규슈", "北海道": "홋카이도", "東北": "도호쿠", "近畿": "긴키", "中国地方": "주고쿠", "四国": "시코쿠", "北陸": "호쿠리쿠"}
_E = {"prc": "중국", "china": "중국", "people's republic of china": "중국", "people's republic of china(prc)": "중국", "people’s republic of china": "중국", "chinese mainland": "중국 본토", "mainland china": "중국 본토", "mainland": "중국 본토", "mainland of china": "중국 본토", "mainland prc": "중국 본토", "prc mainland": "중국 본토", "china mainland": "중국 본토", "within china": "중국",
      "other parts of prc": "중국(홍콩 제외)", "other parts of china": "중국(홍콩 제외)", "mainland and other parts of china": "중국 본토·기타 중국", "prc, excluding hong kong": "중국(홍콩 제외)", "prc including hong kong": "중국(홍콩 포함)", "domestic": "중국 내수", "domestic sales": "중국 내수", "domestic market": "중국 내수", "inside prc": "중국", "outside prc": "해외", "outside china": "해외", "outside mainland china": "중국 본토 외",
      "overseas": "해외", "oversea": "해외", "overseas market": "해외", "overseas markets": "해외", "overseas sales": "해외", "international": "해외", "international sales": "해외", "international markets": "해외", "export": "수출", "export sales": "수출",
      "hong kong": "홍콩", "hong kong sar": "홍콩", "hong kong special administrative region": "홍콩", "hong kong, china": "홍콩", "macau": "마카오", "macao": "마카오", "macao sar": "마카오", "taiwan": "대만", "taiwan, china": "대만", "taiwan region": "대만", "greater china": "중화권",
      "asia": "아시아", "other asia": "기타 아시아", "rest of asia": "기타 아시아", "asia pacific": "아시아·태평양", "asia-pacific": "아시아·태평양", "asia pacific region": "아시아·태평양", "southeast asia": "동남아", "south east asia": "동남아", "south-east asia": "동남아", "south asia": "남아시아", "east asia": "동아시아", "north asia": "북아시아", "central asia": "중앙아시아", "northeast asia": "동북아시아",
      "europe": "유럽", "european": "유럽", "asian": "아시아", "african": "아프리카", "european union": "유럽연합", "pan europe": "범유럽", "eastern europe": "동유럽", "western europe": "서유럽", "northern europe": "북유럽", "central europe": "중유럽", "north america": "북미", "america": "미주", "americas": "미주", "american": "미주", "south america": "남미", "latin america": "중남미", "central america": "중미", "central america and south america": "중남미",
      "united states": "미국", "united states of america": "미국", "usa": "미국", "us": "미국", "u.s.": "미국", "u.s": "미국", "u.s.a.": "미국", "united kingdom": "영국", "uk": "영국", "england": "영국", "canada": "캐나다", "mexico": "멕시코", "brazil": "브라질", "chile": "칠레", "peru": "페루", "argentina": "아르헨티나", "colombia": "콜롬비아",
      "japan": "일본", "korea": "한국", "south korea": "한국", "republic of korea": "한국", "singapore": "싱가포르", "malaysia": "말레이시아", "thailand": "태국", "vietnam": "베트남", "viet nam": "베트남", "indonesia": "인도네시아", "philippines": "필리핀", "india": "인도", "cambodia": "캄보디아", "myanmar": "미얀마", "laos": "라오스", "bangladesh": "방글라데시", "pakistan": "파키스탄", "sri lanka": "스리랑카", "nepal": "네팔", "mongolia": "몽골", "kazakhstan": "카자흐스탄", "uzbekistan": "우즈베키스탄", "brunei": "브루나이",
      "australia": "호주", "new zealand": "뉴질랜드", "oceania": "오세아니아", "africa": "아프리카", "south africa": "남아공", "nigeria": "나이지리아", "egypt": "이집트", "zambia": "잠비아", "congo": "콩고", "drc": "콩고민주공화국", "ethiopia": "에티오피아", "kenya": "케냐", "tanzania": "탄자니아", "ghana": "가나", "morocco": "모로코", "middle east": "중동", "middle east and africa": "중동·아프리카", "saudi arabia": "사우디아라비아", "uae": "UAE", "united arab emirates": "UAE", "dubai": "두바이", "qatar": "카타르", "israel": "이스라엘", "turkey": "튀르키예", "türkiye": "튀르키예", "iran": "이란", "iraq": "이라크",
      "germany": "독일", "france": "프랑스", "italy": "이탈리아", "spain": "스페인", "netherlands": "네덜란드", "belgium": "벨기에", "switzerland": "스위스", "sweden": "스웨덴", "denmark": "덴마크", "norway": "노르웨이", "finland": "핀란드", "ireland": "아일랜드", "poland": "폴란드", "austria": "오스트리아", "portugal": "포르투갈", "greece": "그리스", "czech republic": "체코", "hungary": "헝가리", "romania": "루마니아", "serbia": "세르비아", "russia": "러시아", "ukraine": "우크라이나", "luxembourg": "룩셈부르크", "emea": "유럽·중동·아프리카", "cis": "CIS", "commonwealth of independent states": "CIS",
      "eastern china": "화동", "east china": "화동", "central china": "화중", "northern china": "화북", "north china": "화북", "southern china": "화남", "south china": "화남", "southwestern china": "서남", "southwest china": "서남", "south west china": "서남", "northwestern china": "서북", "northwest china": "서북", "north west china": "서북", "northeast china": "동북", "north east china": "동북", "northeastern china": "동북", "western china": "중국 서부", "west china": "중국 서부",
      "central": "화중", "east": "화동", "western": "중국 서부", "north-east": "동북", "northeast": "동북", "southwest": "서남", "northwest": "서북", "beijing": "베이징", "shanghai": "상하이", "guangdong": "광둥", "shandong": "산둥", "zhejiang": "저장", "jiangsu": "장쑤", "fujian": "푸젠", "yangtze river delta": "창장 삼각주", "pearl river delta": "주장 삼각주"}
_OTHER = re.compile(r"^(?:all )?(?:other|others|elsewhere|rest of (?:the )?world|other (?:countries|regions?|areas?|locations?|jurisdictions?|places|markets?|overseas|geographical (?:regions?|areas?|locations?)|parts of the world|countries ?(?:/|and|or) ?regions?|regions? ?(?:/|and|or) ?countries|countries and areas|foreign countries|overseas countries|overseas markets?))$")
_PREP = (("除く", "제외"), ("を除く", "제외"), ("除き", "제외"), ("含む", "포함"), ("を含む", "포함"))


def _jp(s):
    if s in _J:
        return _J[s]
    m = re.fullmatch(r"(.+?)[(（](.+)[)）]", s)
    if m:
        a, b = _jp(m[1]), m[2]
        q = re.fullmatch(r"(.+?)を?(除く|含む)", b)
        if q:
            w = _jp(q[1])
            return a and w and f"{a}({w} {'제외' if q[2] == '除く' else '포함'})"
        if (q := re.fullmatch(r"除(.+)", b)) or (q := re.fullmatch(r"(.+?)を?以外", b)):
            w = _jp(q[1])
            return a and w and f"{a}({w} 제외)"
        if b == "その他":
            return a and "기타 " + a
        return None
    if (m := re.fullmatch(r"その他の?(.+)", s)) and (a := _jp(m[1])):
        return "기타 " + a
    if (m := re.fullmatch(r"(.+?)[・ ]?(?:その他|の他)", s)) and (a := _jp(m[1])):
        return (a + "·기타") if s.endswith("・その他") else "기타 " + a
    if (m := re.fullmatch(r"(.+)(?:他|等|ほか)", s)) and (a := _jp(m[1])):
        return a + " 등"
    if (m := re.fullmatch(r"(.+?)(?:地域|地区|諸国|各国)", s)) and (a := _jp(m[1])):
        return a
    if (m := re.fullmatch(r"(.+)以外", s)) and (a := _jp(m[1])):
        return a + " 외"
    p = re.split(r"[・、,／/＋+]|及び|および|と", s)
    if len(p) > 1 and all(x in ("東", "西", "南", "北") or _jp(x) for x in p):
        return "·".join("동아시아" if x == "東" else _jp(x) or x for x in p)
    return None


def _en(s):
    s = re.sub(r"\bthe ", "", re.sub(r"\s+", " ", s).strip(" .,:;-–—"))
    if s in _E:
        return _E[s]
    if _OTHER.match(s):
        return "기타 해외" if "overseas" in s or "foreign" in s else "기타" if s in ("other", "others", "elsewhere") else "기타 지역"
    m = re.fullmatch(r"(.+?) ?[(（](.+?)[)）]?", s)
    if m and "(" in s.replace("（", "("):
        a, b = _en(m[1]), m[2].strip().strip("“”\"'")
        if re.fullmatch(r"(?:the )?(?:place|country|location) of domicile|home country|note.*|\d+|prc|the prc|the “prc”?|u\.?s\.?a?\.?|uk", b):
            return a
        q = re.fullmatch(r"(excluding|exclude|except|except for|other than|including|includes|not including) (.+)", b)
        if a and q:
            w = _en(q[2])
            return f"{a}({w} {'포함' if q[1].startswith('inclu') else '제외'})" if w else a if q[1].startswith("inclu") else None
        return None
    if m := re.fullmatch(r"(.+?),? (?:excluding|except(?: for)?|other than|outside(?: of)?) (.+)", s):
        a, b = _en(m[1]), _en(m[2])
        return f"{a}({b} 제외)" if a and b else None
    if (m := re.fullmatch(r"(?:other|rest of|other parts of|elsewhere in) (.+?)(?: countries| regions?| areas?)?", s)) and (a := _en(m[1])):
        return "기타 " + a
    if (m := re.fullmatch(r"(.+?) (?:countries|regions?|areas?|market|markets|province|continent)", s)) and (a := _en(m[1])):
        return a
    p = re.split(r"\s*(?:,? and |/|&|、|,)\s*", s)
    if len(p) > 1 and all(_en(x) for x in p if x):
        return "·".join(_en(x) for x in p if x)
    return None


def ko(raw):
    """회사가 적은 지역 이름 → 한글. 지역이라고 말할 수 없으면 None(그 회사는 안 그린다)."""
    s = unicodedata.normalize("NFKC", raw).replace("(ア", "(ア")
    s = re.sub(r"[ў.．…·]{2,}|(?:[ў.] )+[ў.]?|[※*＊†‡#]+\d*", " ", s)
    s = re.sub(r"(?<=[A-Za-z])\d$", "", s.strip())
    if re.match(r"[^぀-ヿ一-鿿]*[A-Za-z]{2}", s) and not re.search(r"[ぁ-んァ-ヶ]", s) and s not in _J:
        s = re.sub(r"[^\x00-\xffĀ-ſ‘’“”–—ü]+", " ", s).lower()                     # 영문·중문을 나란히 적은 이름(PRC 中國)
        s = re.sub(r"^\s*(?:(?:analysed |analyzed )?by geographical (?:regions?|markets?|areas?|locations?)|including|includes|china)\s*:?\s+(?=\w)|\(\s*$|\bў+", "", s)
        s = re.sub(r"\b(hong kong|macau|macao|taiwan),? ?\(?china\)?(?! mainland)", r"\1", re.sub(r"\s*:\s*\+?$", "", s)).strip()
        s = re.sub(r"\s*\((?:[ivx]+|note.*?)\)$", "", s)
        if s.count(")") != s.count("("):                                   # 윗줄·아랫줄이 잘린 이름 — 무엇을 담는지 모른다
            return None
        return _en(s)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"^(?:海外:|内訳|うち|ー|-|・)", "", s)
    s = re.sub(r"\d$", "", s)
    return _jp(s)


HOME = ("일본", "중국", "중국 본토", "중국 내수", "중국(홍콩 제외)", "홍콩", "마카오", "대만")


def picture(rec, revs=None, since=2017):
    """그림 한 벌 — 규칙은 미국 것(scrape_geo_year.picture)과 같다. 담긴 해마다 이미 합이 맞는 한 벌이라 고르기는 필요 없다."""
    import scrape_geo_year as gy
    if any(ko(m) is None for y in rec["y"].values() for m in y["v"]):
        return None
    p = gy.picture(rec, revs, since, name=ko, pick=lambda y, like: {m: x for m, x in y["v"].items() if x}, home=HOME)
    if p and all(max(x or 0 for x in r[1:]) > .99 * sum(x or 0 for x in r[1:]) for r in p["pts"]):
        return None                                                # 해마다 한 곳이 99% 넘는다 — 나눌 것이 없다
    return p


# ── 새 결산 받기 ────────────────────────────────────────────────────
ANNUAL = re.compile(r"annual results|final results|results for the (?:financial )?year ended|results announcement for the year|全年業績|年度業績", re.I)


def add(rec, out, src):
    """scan 이 찾은 것을 담는다 — 새 서류가 고쳐 적은 작년 값이 옛 값을 덮는다."""
    n = 0
    for (k, hits) in out.items():
        end, mo = k.split("/")
        if mo != "12":
            continue
        h = hits[0]
        if any(ko(m) is None for m in h["v"]):
            continue
        rec["y"][end] = {"tot": round(h["tot"]), "v": {m: round(x) for m, x in h["v"].items()}, "src": src, **({"pct": 1} if h.get("pct") else {})}
        n += 1
    return n


def year(pts, end):
    """end 로 끝나는 열두 달 매출(백만) — 석 달 넷 또는 여섯 달 둘이 고르게 이어질 때만. 가운데 한 분기가 빠진 출처(자금광업 3Q25)는 셈하지 않는다."""
    import hand_next as hn
    for step, n in ((3, 4), (6, 2)):
        es = [hn.near(pts, hn.shift(end, -step * i), 20) for i in range(n)]
        if all(es) and (step == 3 or not hn.near(pts, hn.shift(end, -3), 20) and not hn.near(pts, hn.shift(end, -9), 20)):
            return sum(pts[e] for e in es)
    return None


def cands(rev, key, day, mon=None):
    """[(통화, {(결산 끝날, 12): 매출})] — 그 서류가 다룰 해와 그 전 해. 실적 출처·끝날마다 하나. mon: 아는 결산월(없으면 요 반년의 끝날을 다 대 본다)."""
    import hand_next as hn
    out = []
    for d in rev.s:
        cur, pts = d.get(key) or (None, {})
        for e in sorted(pts, reverse=True):
            if not 15 <= (date.fromisoformat(day) - date.fromisoformat(e)).days <= hn.LATE + 60 or mon and e[5:7] != mon:
                continue
            c = {(x, 12): v * 1e6 for x in (e, hn.near(pts, hn.shift(e, -12), 20)) if x and (v := year(pts, x))}
            if (e, 12) in c:
                out.append((cur, c))
    return out


def read(rec, key, text, day, src, rev):
    mon = max(rec["y"])[5:7] if rec["y"] else None
    for cur, c in cands(rev, key, day, mon):
        if rec.get("cur") and cur and cur != rec["cur"]:
            continue
        out = {}
        scan(text, c, src, out, key[:2])
        if key[:2] == "hk" and not out:
            share(text, c, src, out)
        if add(rec, out, src):
            rec["cur"] = rec.get("cur") or cur
            return True
    return False


YUHO = "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/{}.pdf"


def yuho(ecode, end):
    """[(날짜, 주소)] — 결산 끝날이 end 인 유가증권보고서. 번호는 EDINET DB 대주주 표의 doc_id(무료 하루 100건), 글은 EDINET 원문 PDF.
    회사에 따라 fiscal_year 를 달리 세도 표의 합이 그 해 매출과 맞아야 담기므로 다른 해가 들어오지 않는다."""
    import hand_next as hn
    import scrape_seg_jp_edinetdb as sj
    rows = json.loads(sj.get(f"{sj.BASE}/companies/{ecode}/major-shareholders", key=True)).get("data") or []
    ids = {r["doc_id"] for r in rows if r.get("doc_id") and r.get("period") == "annual" and str(r.get("fiscal_year")) == end[:4]}
    return [(hn.shift(end, 3), YUHO.format(i)) for i in sorted(ids)]


def probe():
    """유가증권보고서 길 되짚기 — 이토추의 마지막 해를 번호 찾기부터 표 읽기까지 다시 해 본다(저장 안 함)."""
    import hand_next as hn
    old = json.loads(OUT.read_text(encoding="utf-8"))["stocks"]["jp:8001"]
    end = max(old["y"])
    docs = yuho("E02497", end)
    print("서류", docs)
    rec = {"cur": old["cur"], "y": {}}      # 결산월도 모르는 채로
    rev = hn.Rev()
    for day, url in docs:
        b = hn.http(url, hn.G_JP)
        print("PDF", len(b or b""), "읽음", bool(b) and read(rec, "jp:8001", hn.pdf_text(b)[0], day, url.rsplit("/", 1)[-1], rev))
    print("같은 값" if (rec["y"].get(end) or {}).get("v") == old["y"][end]["v"] else f"다르다 {rec['y']}")


def main():
    import hand_next as hn
    t0 = time.time()
    db = json.loads(OUT.read_text(encoding="utf-8"))
    st, seen = db["stocks"], db.setdefault("seen", {})
    rev = hn.Rev()
    today = date.today().isoformat()
    since = (date.today() - timedelta(days=45)).isoformat()
    got, bad, opened = [], [], 0

    def left():
        return SECS - (time.time() - t0)
    # 홍콩 — 본결산 공고가 난 회사 모두(지역을 새로 적기 시작한 회사도)
    for code in sorted(hn._HK()):
        for day, url, title in hn.hk_docs(code, since):
            if url in seen or not ANNUAL.search(title) or left() < 60:
                continue
            key = "hk:" + code
            if not cands(rev, key, day):
                continue                                       # 실적 칸이 아직 안 들어왔다 — 다음에
            seen[url] = today
            opened += 1
            b = hn.http(url, hn.G_HK)
            rec = st.get(key) or {"y": {}}
            if b and read(rec, key, hn.pdf_text(b)[0], day, url.rsplit("/", 1)[-1], rev):
                st[key] = rec
                got.append(key)
            elif key in st:
                bad.append(key)
    # 일본 — 마지막 해의 이듬해 서류가 날 때가 된 회사만
    ecodes, asked = None, 0
    for key in sorted(k for k in st if k.startswith("jp:")):
        rec, end = st[key], max(st[key]["y"])
        due = hn.shift(end, 12)
        wait = 28 if rec.get("doc") == "T" else 75
        if (date.fromisoformat(due) + timedelta(days=wait)).isoformat() > today or date.today() > date.fromisoformat(due) + timedelta(days=300) or left() < 60:
            continue
        if seen.get(key) and seen[key] > (date.today() - timedelta(days=6)).isoformat():
            continue
        if rec.get("doc") != "T":
            if asked >= PER_RUN:                               # EDINET DB 하루 100건을 다른 수집기와 나눠 쓴다 — 남은 회사는 다음 차례에
                continue
            asked += 1
        seen[key] = today
        opened += 1
        try:
            if rec.get("doc") == "T":
                docs = [(d, u, None) for d, u, ti in hn.jp_docs(key[3:], due) if hn.jp_kind(ti) == "T"]
            else:
                if ecodes is None:
                    import scrape_seg_jp_edinetdb as sj
                    ecodes = sj.ecode_map()
                docs = [(d, u, None) for d, u in yuho(ecodes[key[3:]], due)]
            ok = False
            for day, url, _ in docs:
                b = hn.http(url, hn.G_JP)
                ok = bool(b) and read(rec, key, hn.pdf_text(b)[0], day, url.rsplit("/", 1)[-1], rev) or ok
            (got if ok else bad).append(key)
        except Exception as e:                                  # noqa: BLE001 — 한 회사가 막혀도 나머지는 받는다
            bad.append(f"{key}({str(e)[:60]})")
    db["seen"] = {k: d for k, d in seen.items() if d > (date.today() - timedelta(days=400)).isoformat()}
    if opened:
        OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"연간 지역(일본·홍콩): 연 서류 {opened} · 새로 담음 {len(got)} {got[:20]} · 못 읽음 {len(bad)} {bad[:20]}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--read"]:
        o = {}
        e, tot = sys.argv[4], float(sys.argv[5])
        c = {(e, 12): tot}
        if len(sys.argv) > 6:
            c[(str(int(e[:4]) - 1) + e[4:], 12)] = float(sys.argv[6])
        scan(Path(sys.argv[3]).read_text(encoding="utf-8", errors="ignore"), c, sys.argv[3], o, sys.argv[2])
        print({k: {ko(m) or "?" + m: x for m, x in v[0]["v"].items()} for k, v in o.items()})
    elif sys.argv[1:2] == ["--probe"]:
        probe()
    else:
        main()
