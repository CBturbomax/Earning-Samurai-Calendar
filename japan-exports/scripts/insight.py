"""수출입 화면 맨 위 「수출과 관련 종목」 — 품목 통계가 그 품목을 파는 회사의 매출을 얼마나 대변하는지 매번 다시 잰다.

짝(insight_pairs.json)은 사업 근거로 사람이 고르고, 숫자는 전부 여기서 계산한다. 상관이 낮은 회사도 그대로 싣는다(낮다는 것도 답이다).
전사·사업부·지역 매출 상관을 나란히 싣는다(by) — 지역은 그 품목이 팔리는 곳(REGION)이고, 수출은 해외 매출이다. kin 이 있는 줄은 그 품목을 더 잘게 나눈 것이다(손목시계 → 기계식·쿼츠).
  품목  japan-exports/data/detail.json.gz(HS6·9자리 전체) + main.json(주요 49개) · us-trade/data(주요 + 신고가 목록 + watch) · data/eu.json(유럽) · asean-trade/data/asean.json(동남아)
  회사  다 만들어진 index.html 의 실적 자료(realtime/pack.load_payload — 조각 판이어도 똑같이 읽는다)
  한국  japan-exports/data/korea.json(공장·본사 신고지별 수출, korea.py) · 행선지 dest.json(dest.py)
  주가  data/px_s*.json 의 2년 주봉(px.yml, 평일 두 번) · japan-exports/data/prices.json 의 5년 월봉(prices.py)
결과는 japan-exports/data/insight.json 한 장(jp 일본 수출 · ex 미국 수출 · im 미국 수입 · kx 한국 회사별 수출 · px 주가 · co 회사별 종합). 주인은 japan-exports.yml.
상관은 분기 전년비끼리, 10쌍 이상일 때만. 품목은 상관 0.6 이상인 회사가 한 곳은 있어야 싣는다.
"""
import datetime as dt
import gzip
import json
import re
import statistics as st
import sys
from pathlib import Path

import korea

REPO = Path(__file__).resolve().parents[2]
PAIRS = Path(__file__).with_name('insight_pairs.json')
TARGET = REPO/'japan-exports'/'data'/'insight.json'
MIN_N, MIN_R, LOW, STALE, MONTHS = 10, .5, .4, 3, 60
# 최근 네 분기 매출이 이보다 작으면 중소형 — 화면에서 따로 모아 보여 준다
SMALL = {'JPY': 150e9, 'USD': 1.5e9, 'EUR': 1.5e9, 'KRW': 1.5e12, 'CNY': 10e9, 'HKD': 10e9}


FIRST = '2021-01'
PLACE = {'WORLD': '전 세계', 'EXT_EU27_2020': '유럽 밖', 'EU27_2020': '유럽', '103': '한국', '105': '중국', '106': '대만', '110': '베트남', '111': '태국',
         '113': '말레이시아', '117': '필리핀', '118': '인도네시아', 'JP': '일본', 'CN': '중국', 'KR': '한국', 'TW': '대만', 'VN': '베트남', 'TH': '태국',
         'ID': '인도네시아', 'MY': '말레이시아', 'PH': '필리핀', 'SG': '싱가포르', 'BD': '방글라데시', 'IL': '이스라엘', 'US': '미국', 'MX': '멕시코',
         'CH': '스위스', 'FR': '프랑스', 'IT': '이탈리아', 'DE': '독일', 'BE': '벨기에', 'NL': '네덜란드', 'IE': '아일랜드', 'SE': '스웨덴'}
AFTER = 2023*4   # 1Q23. 이 앞의 YoY 에는 봉쇄 해제 반등이 섞여 있다
ABROAD = '해외 합계'
AHEAD = .15     # 한 분기 뒤 매출과의 상관이 이만큼 더 높아야 '먼저 움직이는' 품목으로 본다
CUR = {'jp': 'JPY', 'ji': 'JPY', 'ee': 'EUR', 'ei': 'EUR'}   # 나머지는 달러
SEA = '동남아|아세안|태국|인도네시아|말레이시아|필리핀'
# 화면마다 견줄 지역 — 앞에 적은 것부터 찾는다
REGION = {'im': ('미국', '북미', '미주|아메리카'), 'ei': ('유럽|EMEA',), 'si': (SEA, '아시아'), 'ji': ('일본',),
          **{m: ('해외',) for m in ('jp', 'ex', 'ee', 'sx', 'kx')}}
SECTORS = Path(__file__).with_name('insight_sectors.json')
HOME = {'jp': '일본|국내', 'us': '미국', 'kr': '한국|국내|대한민국'}


def codes(market):
    """수집기가 신고가 여부와 상관없이 늘 남겨 둘 품목 코드."""
    return {c for p in json.loads(PAIRS.read_text(encoding='utf-8'))[market] for c in p.get('codes') or [p['id'].removeprefix(market)]}


def add(table, wanted):
    """여러 코드를 더한 {달: 값}. 하나라도 없으면 None — 몇 개만 더한 값을 품목 전체인 것처럼 쓰지 않는다."""
    if any(c not in table for c in wanted):
        return None
    months = set.intersection(*(set(table[c]) for c in wanted))
    return {m: sum(table[c][m] for c in wanted) for m in months}


def label(t):
    return f'{t % 4 + 1}Q{t // 4 % 100:02d}'


def index(text):
    m = re.fullmatch(r'([1-4])Q(\d\d)', text or '')
    return (2000 + int(m[2])) * 4 + int(m[1]) - 1 if m else None


def quarters(months):
    """석 달이 다 있는 분기만 더한다."""
    out = {}
    for ym in months:
        year, month = int(ym[:4]), int(ym[5:])
        if month % 3 == 0:
            three = [months.get(f'{year}-{m:02d}') for m in (month-2, month-1, month)]
            if all(v is not None for v in three):
                out[year*4 + month//3 - 1] = sum(three)
    return out


def yoy(values):
    return {t: v/values[t-4]-1 for t, v in values.items() if (values.get(t-4) or 0) > 0}


def fit(item, sales, lag):
    """(상관, 견준 분기 수, 방향이 같았던 분기 수). 못 재면 None."""
    ts = [t for t in item if t+lag in sales]
    if len(ts) < MIN_N:
        return None
    a, b = [item[t] for t in ts], [sales[t+lag] for t in ts]
    if not st.pstdev(a) or not st.pstdev(b):
        return None
    return st.correlation(a, b), len(ts), sum((x > 0) == (y > 0) for x, y in zip(a, b))



def steady(item, sales, lag):
    """전 기간과 2023년 이후를 따로 재서 낮은 쪽. 2022년 봉쇄 해제 반등만으로 높게 나온 짝을 거른다."""
    whole, since = fit(item, sales, lag), fit({t: v for t, v in item.items() if t >= AFTER}, sales, lag)
    return min(whole, since, key=lambda f: f[0]) if whole and since else whole


def sales_of(page, key, name):
    """회사 한 곳의 분기 매출 — '전체', 사업부 이름, '지역:이름'. 없으면 None."""
    if name == '전체':
        points, column = (page['fin'].get(key) or {}).get('points') or [], 1
    else:
        block = page['geo' if name.startswith('지역:') else 'seg'].get(key) or {}
        names, name = block.get('names') or [], name.removeprefix('지역:')
        if name not in names:
            return abroad(key, block) if name == ABROAD else None
        points, column = block['pts'], names.index(name)+1
    return {index(p[0]): p[column] for p in points if index(p[0]) and len(p) > column and p[column]} or None


def abroad(key, block):
    """지역 매출에서 본국 한 줄을 뺀 나머지 합. 본국 줄이 하나로 떨어지지 않으면 None — 어림하지 않는다."""
    names, home = block.get('names') or [], HOME.get(key[:2])
    mine = [i for i, n in enumerate(names, 1) if home and re.match(home, n)]
    if len(mine) != 1:
        return None
    out = {}
    for p in block['pts']:
        rest = [v for i, v in enumerate(p) if i and i != mine[0] and v is not None]
        if index(p[0]) and len(p) > mine[0] and p[mine[0]] and rest and sum(rest) > 0:
            out[index(p[0])] = sum(rest)
    return out or None


def region_of(page, key, market):
    """그 품목이 팔리는 곳의 지역 매출 이름('지역:…'). 회사가 나눠 내지 않으면 None."""
    names = (page['geo'].get(key) or {}).get('names') or []
    for want in REGION[market]:
        for n in names:
            if re.search(want, n) and not re.search(r'제외|외\)|비 미국|기타|조정', n) and not (want == '아시아' and '일본' in n):
                return '지역:'+n
        if want == '일본' and key.startswith('jp:') and '국내' in names:
            return '지역:국내'
    return '지역:'+ABROAD if REGION[market] == ('해외',) and sales_of(page, key, '지역:'+ABROAD) else None


def is_small(page, key):
    sales = sales_of(page, key, '전체') or {}
    year = [sales[t] for t in sorted(sales)[-4:]]
    return len(year) == 4 and sum(year) < SMALL.get((page['fin'].get(key) or {}).get('cur'), 0)


def back(month, n):
    y, m = divmod(int(month[:4])*12+int(month[5:])-1-n, 12)
    return f'{y}-{m+1:02d}'


def grow(months, keys):
    """달 묶음의 전년비(%). 한 달이라도 비면 None."""
    now, old = [months.get(k) for k in keys], [months.get(back(k, 12)) for k in keys]
    return None if None in now or None in old or sum(old) <= 0 else round((sum(now)/sum(old)-1)*100)


def signal(now, before, top, last):
    """석 달 전년비(now) · 석 달 전의 그것(before) · 1년 안 최고(top) · 최근 한 달 전년비(last)."""
    if now < 10 and now > before+5 and last > now:
        return '회복'
    if now < 3:
        return '부진'
    if now < before-4 and now <= top*.72 and last <= now:
        return '둔화'
    if now > before+5 and now >= 10:
        return '가속'
    return '강세' if now >= 20 else '보합'


def prices(repo=REPO):
    """2년 주봉 {열쇠: [[날짜, 종가], …]}."""
    out = {}
    for f in sorted((repo/'data').glob('px_s*.json')):
        db = json.loads(f.read_text(encoding='utf-8'))
        for key, (start, closes) in {**(db.get('w') or {}), **(db.get('kr') or {})}.items():
            day = dt.date.fromisoformat(start)
            out[key] = [((day+dt.timedelta(7*i)), c) for i, c in enumerate(closes) if c]
    return out


def row_of(table):
    """{달: 값} → [첫 달, [값…]]. 빈 달은 None."""
    if not table:
        return None
    keys = [min(table)]
    while keys[-1] < max(table):
        keys.append(back(keys[-1], -1))
    return [keys[0], [table.get(k) for k in keys]]


def monthly(weeks, long=None):
    """달마다 마지막 종가 [첫 달, [값…]] 과 최근 13주 등락(%). long = 5년 월봉(있으면 그것을 싣는다)."""
    first, values = long or row_of({f'{d:%Y-%m}': c for d, c in weeks})
    if weeks and len(weeks) > 13:
        r3 = round((weeks[-1][1]/weeks[-14][1]-1)*100)
    else:
        r3 = round((values[-1]/values[-4]-1)*100) if len(values) > 3 and values[-4] else None
    return [first, values, r3]


def price_yoy(row):
    """[첫 달, [월말 종가…]] → 분기 평균 주가의 전년비."""
    return yoy(quarters({back(row[0], -i): v for i, v in enumerate(row[1]) if v}))


def route(row, market, catalog):
    """(어디에서, 어디로, 품목) — 화면에 「일본 → 유럽 · 게임기」로 적는다."""
    c, places = catalog.get(row['id']) or {}, lambda codes: '·'.join(PLACE[x] for x in codes)
    region = lambda codes: '동남아' if len(codes) > 1 else places(codes)
    partner = (c.get('partner') or 'WORLD').split('+')
    ends = {'kx': lambda: ('한국', '전 세계'), 'jp': lambda: ('일본', '전 세계'), 'ex': lambda: ('미국', '전 세계'), 'im': lambda: ('전 세계', '미국'),
            'ji': lambda: (places(partner), '일본'), 'ei': lambda: (places(partner), '유럽'), 'ee': lambda: (places(c['reporters']), places(partner)),
            'sx': lambda: (region(c['places']), '전 세계'), 'si': lambda: (places(c['origin'].split('+')) if c.get('origin') else '전 세계', region(c['places']))}
    names = '|'.join(sorted({*PLACE.values(), '아시아', '유럽', '동남아'}, key=len, reverse=True))
    return [*ends[market](), re.sub(rf'^(?:{names})(?:·(?:{names}))*산? ', '', row['name'])]


# 회사가 영어로만 적는 사업부·지역 이름을 화면에서는 한글로
HANGUL = {'Footwear': '신발', 'Fashion & Leather Goods': '패션·가죽', 'Watches': '시계', 'Watches & Jewelry': '시계·주얼리',
          'Luxe': '럭셔리', 'Consumer Products': '대중 화장품', 'Americas': '미주', 'Europe': '유럽', 'EMEA': '유럽·중동·아프리카'}


def company(pair, item, quarter, page, market='jp'):
    """같은 분기로 잰 것과 매출을 한 분기 뒤로 민 것 가운데 하나 — 한 분기 뒤가 뚜렷이(AHEAD) 더 맞으면 그쪽을 싣고 lead 로 표시한다."""
    now, why = against({**pair, 'lag': 0}, item, quarter, page, market)
    after, late = against({**pair, 'lag': 1}, item, quarter, page, market)
    if after and after['r'] >= .7 and (not now or after['r'] >= now['r']+AHEAD):
        return dict(after, lead=1) if now else after, ''
    return (after, late) if pair['lag'] == 1 and after else (now, why)


def against(pair, item, quarter, page, market='jp'):
    """품목 하나 × 회사 하나. 돌려주는 것: (화면에 실을 것 또는 None, 까닭)."""
    sales = sales_of(page, pair['key'], pair['sales'])
    if not sales:
        return None, '매출 없음'
    comp = yoy(sales)
    found = steady(item, comp, pair['lag'])
    if not found:
        return None, '견줄 분기 부족'
    if max(comp) < quarter-STALE:
        return None, '매출이 멈춤'
    start = min(item)

    def short(name):
        name = name.removeprefix('지역:')
        return {'전체': '', ABROAD: '해외'}.get(name, HANGUL.get(name, name))
    line = lambda name, comp, got: dict(sales=short(name), of=name, r=round(got[0], 2), n=got[1], same=got[2],
                                        comp={label(t): round(v*100) for t, v in sorted(comp.items()) if t >= start})
    # 같은 회사를 전사·지역 매출로도 잰다. 분기 구간이 많이 다르면 견줄 수 없으니 뺀다
    overlap = lambda table: sum(t+pair['lag'] in table for t in item)
    by, where = [], region_of(page, pair['key'], market)
    # 그 나라에서 만들어 내보내는 물건은 본국 법인 매출로만 잰다(코스맥스 한국산 스킨케어 = 국내 매출). 해외 공장 매출이 섞인 전사와 견주지 않는다
    made = re.match(f"지역:(?:{HOME.get(pair['key'][:2], '-')})", pair['sales'])
    for name in () if made else dict.fromkeys(('전체', where)):
        if not name or short(name) == short(pair['sales']):
            continue
        other = yoy(sales_of(page, pair['key'], name) or {})
        got = steady(item, {t: v for t, v in other.items() if t in comp}, pair['lag'])
        if got and overlap(other) >= overlap(comp)-3 and max(other) >= quarter-STALE:
            by.append(line(name, other, got))
    main = line(pair['sales'], comp, found)
    # 지역 매출을 나눠 내는 회사는 그 물건이 팔리는 지역이 먼저다. 그것으로 읽히지 않을 때만 가장 잘 맞는 매출로 바꾼다
    better = next((b for b in by if b['of'] == where and b['r'] >= MIN_R), None) if pair['sales'] == '전체' else None
    better = better or (max(by, key=lambda b: b['r'], default=main) if main['r'] < MIN_R else main)
    if better is not main and better['r'] >= MIN_R:
        by[by.index(better)], main = main, better
    if main['r'] < LOW and not pair.get('main') and fit(item, comp, pair['lag'])[0] >= .6:
        return None, f'2023년 이후 상관 {main["r"]}'
    return dict(co=pair['co'], key=pair['key'], lag=pair['lag'], **main,
                **({'small': 1} if is_small(page, pair['key']) else {}), **({'main': 1} if pair.get('main') else {}), **({'by': by} if by else {})), ''


def measure(row, months, page, say=print, market='jp'):
    """품목 하나를 잰다. 돌려주는 것: (화면에 실을 것 또는 None, 자료를 못 찾은 회사 수)."""
    if not months:
        say(f'  {row["name"]}: 품목 없음')
        return None, len(row['cos'])
    month, item = max(months), yoy(quarters(months))
    three = [grow(months, [back(month, i+k) for k in range(3)]) for i in range(13)]
    last, quarter = grow(months, [month]), int(month[:4])*4+(int(month[5:])-1)//3
    if None in (three[0], three[3], last):
        say(f'  {row["name"]}: 최근 달이 빔')
        return None, len(row['cos'])
    cos, lost = [], 0
    for pair in row['cos']:
        got, why = company(pair, item, quarter, page, market)
        if got:
            cos.append(got)
        else:
            lost += 1
            say(f'  {row["name"]} → {pair["co"]}: {why}')
    cos.sort(key=lambda c: -c['r'])
    # own = 그 회사 공장·본사가 신고한 수출이라 상관과 상관없이 그 회사 것이다
    # keep = 상관이 낮아도 보고 싶어 하신 품목(미국 화장품 수입과 에이피알·실리콘투) — 낮으면 낮다고 보여 준다
    if not cos or cos[0]['r'] < MIN_R and not (row.get('kin') or row.get('keep') or row.get('own')):
        say(f'  {row["name"]}: 상관 {MIN_R} 이상인 회사가 없음')
        return None, lost
    first = (int(month[5:])-1)//3*3+1
    shown = [back(month, i) for i in range(MONTHS-1, -1, -1)]
    shown = [m for m in shown if m >= min(months)]
    return dict(id=row['id'], name=row['name'], **({k: row[k] for k in ('kin', 'raw', 'own') if row.get(k)}), month=month, y3=three[0], was=three[3],
                sig=signal(three[0], three[3], max(v for v in three if v is not None), last),
                v=[months.get(m) for m in shown], g=[grow(months, [m]) for m in shown],
                now=[label(quarter), grow(months, [f'{month[:4]}-{m:02d}' for m in range(first, int(month[5:])+1)])],
                item={label(t): round(v*100) for t, v in sorted(item.items())}, cos=cos), lost


def items_of(pairs):
    """화면별 품목 월별 값 {짝의 id: {달: 값}}."""
    read = lambda path: json.loads((REPO/path).read_text(encoding='utf-8'))
    main, hits = read('japan-exports/data/main.json'), read('japan-exports/data/discovery.json')
    jp = {i['code']: i['values'] for i in hits['items']+hits.get('watch', [])}
    detail = REPO/'japan-exports/data/detail.json.gz'
    if detail.exists():
        doc = json.loads(gzip.decompress(detail.read_bytes()))
        jp.update({c: dict(zip(doc['months'], v)) for c, v in doc['values'].items()})
    jp.update({i['id']: dict(zip(main['months'], i['value'])) for i in main['items']})
    trade, found = read('us-trade/data/trade.json'), read('us-trade/data/discovery.json')
    flow = {'export': 'ex', 'import': 'im'}
    us = {flow[i['flow']]+i['code']: i['values'] for i in found['items']+found.get('watch', [])}
    values = {i['id']: i['values'] for i in trade['items']}
    for i in read('us-trade/catalog.json'):
        if len(i['codes']) == 1:
            us[flow[i['flow']]+i['codes'][0]] = values[i['id']]
    for row in pairs['jp']:
        if row.get('codes'):
            jp[row['id']] = add(jp, row['codes'])
    # 2021년부터만 — 2020년 봄 봉쇄와 그 반동이 들어가면 무관한 회사까지 상관이 높게 나온다
    since = lambda path: {i['id']: {m: v for m, v in i['values'].items() if m >= FIRST} for i in read(path)['items']} if (REPO/path).exists() else {}
    eu, ji, asean = (since(f) for f in ('japan-exports/data/eu.json', 'japan-exports/data/imports.json', 'asean-trade/data/asean.json'))
    # 발표월이 어긋나면 품목마다 가진 마지막 달로 잰다
    kx = korea.items(read('japan-exports/data/korea.json')) if (REPO/'japan-exports/data/korea.json').exists() else {}
    kx = {k: {m: v for m, v in t.items() if m >= FIRST} for k, t in kx.items()}
    return {'kx': kx, 'jp': jp, 'ji': ji, 'ex': us, 'im': us, 'ee': eu, 'ei': eu, 'sx': asean, 'si': asean}


def compare(out, page, weeks, long):
    """주가를 붙인다 — px 월말 주가 · amt 분기 매출(100만 단위, 통화) · 회사마다 품목↔주가(pi), 매출↔주가(ps) 상관."""
    rows = [(i, c) for m in out.values() for i in m for c in i['cos']]
    keys = sorted({c['key'] for _, c in rows})
    px = {k: monthly(weeks.get(k), long.get(k)) for k in keys if weeks.get(k) or long.get(k)}
    rise, amt = {k: price_yoy(v) for k, v in px.items()}, {}
    for item, c in rows:
        for base in (c, *c.get('by', [])):
            sales = sales_of(page, c['key'], base.pop('of'))
            shown = sorted(t for t in sales if t >= index('1Q21'))
            amt.setdefault(c['key'], {'cur': (page['fin'].get(c['key']) or {}).get('cur') or ''})[base['sales']] = [
                label(shown[0]), [float(f'{sales[t]/1e6:.5g}') if t in sales else None for t in range(shown[0], shown[-1]+1)]]
            got = steady({t: v for t, v in yoy(sales).items() if t >= index('1Q22')}, rise.get(c['key'], {}), 0)
            if got:
                base['ps'] = round(got[0], 2)
        for name, column in (('', 1), ('op', 2)):    # 전사 매출과 영업이익은 늘 싣는다
            points = {index(p[0]): p[column] for p in (page['fin'].get(c['key']) or {}).get('points') or []
                      if len(p) > column and p[column] is not None and (index(p[0]) or 0) >= index('1Q21')}
            if points:
                amt[c['key']].setdefault(name, [label(min(points)), [float(f'{points[t]/1e6:.5g}') if t in points else None for t in range(min(points), max(points)+1)]])
        got = steady({index(q): v/100 for q, v in item['item'].items() if index(q) >= index('1Q22')}, rise.get(c['key'], {}), 0)
        if got:
            c['pi'] = round(got[0], 2)
    return px, amt


def places_of(row, places, total):
    """행선지별 석 달 전년비 — [[이름, 전년비, 석 달 전의 그것, 최근 1년 비중]…], 비중 10% 이상. 합이 품목 값과 다르면 싣지 않는다."""
    whole, month = (places or {}).get('전체') or {}, row['month']
    year, three = [back(month, i) for i in range(12)], lambda t, k: grow(t, [back(month, k+i) for i in range(3)])
    if any(not whole.get(m) or abs(whole[m]/(total.get(m) or 1)-1) > .001 for m in year):
        return []
    size, out = sum(whole[m] for m in year), []
    for name, t in places.items():
        share = sum(t.get(m, 0) for m in year)/size*100
        if name != '전체' and share >= 10 and three(t, 0) is not None:
            out.append([name, three(t, 0), three(t, 3), round(share)])
    return sorted(out, key=lambda x: -x[3])


def cover(row, market, amt, name, rates):
    """그 품목의 금액 ÷ 견준 매출(최근 네 분기 합, 분기 평균 환율). 못 재면 None."""
    sales, cur = amt.get(name), amt.get('cur')
    if not sales:
        return None
    goods = quarters({back(row['month'], len(row['v'])-1-i): v for i, v in enumerate(row['v']) if v is not None})
    sold = {index(sales[0])+i: v for i, v in enumerate(sales[1]) if v}
    rate = lambda c, t: 1 if c == 'USD' else (rates.get(c) or {}).get(f'{t//4}-{t % 4*3+3:02d}')
    ts, unit = sorted(set(goods) & set(sold))[-4:], 1000 if market in ('jp', 'ji') else 1
    money = [(rate(CUR.get(market, 'USD'), t), rate(cur, t)) for t in ts]
    if len(ts) < 4 or any(None in m for m in money):
        return None
    return sum(goods[t]*unit/a/1e6 for t, (a, _) in zip(ts, money))/sum(sold[t]/b for t, (_, b) in zip(ts, money))


def weight(amt, name):
    """견준 매출이 전사 매출에서 차지하는 비중(최근 네 분기). 못 재면 절반으로 친다."""
    part, whole = (amt.get(n) or [None, []] for n in (name, ''))
    return min(1, sum(part[1][-4:])/sum(whole[1][-4:])) if part[0] and whole[0] and None not in part[1][-4:]+whole[1][-4:] and sum(whole[1][-4:]) > 0 else .5


def rank(c, ratio, share=.5, own=False):
    """무엇을 먼저 보여 줄까 — 매출과의 상관에, 금액이 그 회사 매출과 견줄 만한 크기인지와 그 매출이 회사에서 큰 몫인지를 얹는다."""
    size = 0 if ratio is None else .1 if .2 <= ratio <= 1.6 else 0 if .05 <= ratio <= 4 else -.1
    return c['r']+size+share*.2+(.1 if own else 0)


GOOD, BAD = ('가속', '강세', '회복', '보합'), ('둔화', '부진')


def verdicts(out, sectors, rates=None):
    """회사마다 관련 지표를 모두 모아 한 방향인지 본다 — 품목(상관 0.5 이상) · 행선지 · 견준 매출 · 영업이익.
    state: 3 모두 강함 · 1 엇갈림 · 0 모두 꺾임 · -1 매출과의 상관이 낮아(LOW 미만) 갈래에 넣지 않음. 하나라도 꺾였으면 3 이 될 수 없다."""
    where = {k: s for s, keys in sectors.items() for k in keys}
    newest = max(r['month'] for m in MARKETS for r in out.get(m, []))
    late = back(newest, 4)
    found = {}
    for m in MARKETS:
        for row in out.get(m, []):
            for c in row['cos']:
                if (c['r'] >= MIN_R or row.get('own')) and row['month'] >= late and not row.get('cost'):
                    found.setdefault(c['key'], []).append((m, row, c))
    rows = []
    for key, lines in found.items():
        amt = out['amt'].get(key, {})
        worth = lambda x: rank(x[2], cover(x[1], x[0], amt, x[2].get('sales', ''), rates or {}), weight(amt, x[2].get('sales', '')), x[1].get('own'))
        fits = lambda x: .02 <= (cover(x[1], x[0], amt, x[2].get('sales', ''), rates or {}) or 0) <= 5    # 회사 매출과 견줄 만한 크기일 때만 '먼저 움직인다'고 한다
        lines.sort(key=lambda x: (-x[2].get('main', 0), -worth(x), x[1]['id']))    # 주력 품목(main)이 상관보다 먼저 — 에이피알은 미용기기가 아니라 화장품
        lines = [x for i, x in enumerate(lines) if all(x[1]['v'] != y[1]['v'] for y in lines[:i])]    # 상위·하위 코드가 같은 품목
        marks = [1 if r['sig'] in GOOD and r['y3'] >= 10 else -1 if r['sig'] in BAD or r['y3'] < 0 else 0 for _, r, _ in lines]
        first = lines[0]
        ways = [1 if y >= 5 else -1 if y < 0 else 0 for _, r, _ in lines for _, y, _, _ in r.get('to', [])]
        sales = list(first[2]['comp'].values())[-1]
        op = out['amt'].get(key, {}).get('op')
        now, old = (op[1][-1], op[1][-5]) if op and len(op[1]) > 4 else (None, None)
        gain = None if now is None or old is None else round((now/old-1)*100) if old > 0 else None
        profit = 0 if now is None or old is None else 1 if now > 0 and now >= old*1.05 else -1 if now < old else 0
        every = marks+ways+[1 if sales >= 5 else -1 if sales < 0 else 0]
        state = 3 if min(marks) > 0 and min(every) >= 0 and every[-1] > 0 and profit >= 0 else 0 if max(marks) < 0 else 1
        if state == 3 and max(c['r'] for _, _, c in lines) < LOW:    # 수출만 좋고 매출과는 따로 논다 — 갈래에 넣지 않고 검색에서만 보인다
            state = -1
        mean = st.mean(max(-50, min(100, r['y3'])) for _, r, _ in lines)
        speed = st.mean(max(-30, min(30, r['y3']-r['was'])) for _, r, _ in lines)
        score = min(len(lines), 3)*8+mean*.3+speed*.3+first[2]['r']*15+max(0, min(100, gain or 0))*.1+min(60, max(0, sales))*.15+(5 if profit > 0 else 0)+(25 if where.get(key) in ('소비재', '의료·바이오') else 0)    # 소비재·의료를 앞에 둔다
        rows.append(dict(key=key, co=first[2]['co'], sec=where.get(key, '기타'), state=state, score=round(score, 1), op=gain, **({'lead': 1} if first[2].get('lead') and fits(first) else {}),
                         ev=[[m, r['id'], v] for (m, r, _), v in zip(lines, marks)]))
    return sorted(rows, key=lambda x: (-x['state'], -x['score']))


TURN, SURE, HEAVY = 10, .65, .2


def turns(out, rates=None):
    """매출이 아직 안 나온 분기의 수출입이 지난 발표 분기보다 뚜렷이(TURN %p) 빨라졌거나 꺾인 회사 — 화면 맨 위의 「빨라짐 · 꺾임」.
    회사마다 주력 품목 하나(없으면 가장 잘 맞는 것)로만 보고, 매출과 같이 가고(SURE) 그 매출이 회사에서 작지 않을 때(HEAVY)만 싣는다.
    한 달만 튄 것을 막으려고 그 분기에 나온 달이 모두 같은 쪽이어야 한다."""
    rows, table = [], {(m, r['id']): r for m in MARKETS for r in out.get(m, [])}
    for co in out['co']:
        key, amt, lines = co['key'], out['amt'].get(co['key'], {}), []
        for m, name, _ in co['ev']:
            row = table[m, name]
            lines.append((m, row, next(c for c in row['cos'] if c['key'] == key)))
        market, row, c = max(lines, key=lambda x: (x[2].get('main', 0), x[2]['r']))
        done, (now, y) = list(c['comp'])[-1], row['now']
        before, ahead = row['item'].get(done), index(now)-index(done)
        if c['r'] < SURE or not 1 <= ahead <= 2 or None in (before, y) or c['sales'] and weight(amt, c['sales']) < HEAVY:
            continue
        ratio = cover(row, market, amt, c['sales'], rates or {})
        if not row.get('own') and not (ratio and .1 <= ratio <= 5):
            continue
        months = [g for g in row['g'][-((int(row['month'][5:])-1) % 3+1):] if g is not None]
        up = y-before >= TURN and y >= TURN and min(months, default=-99) >= before+TURN*.8
        down = before-y >= TURN and y <= TURN*1.5 and max(months, default=999) <= before-TURN*.8
        if up or down:
            rows.append(dict(key=key, ev=[market, row['id']], up=int(up), was=[done, before], now=[now, y], score=round(min(abs(y-before), 50)*c['r'], 1)))
    return sorted(rows, key=lambda x: -x['score'])


MARKETS = ('jp', 'ji', 'ex', 'im', 'ee', 'ei', 'sx', 'si', 'kx')


def build(pairs, items, page, weeks, say=print, long=None, catalog=None, places=None, rates=None):
    out = {}
    for market, rows in pairs.items():
        good, lost, total = [], 0, sum(len(r['cos']) for r in rows)
        for row in rows:
            got, miss = measure(row, items[market].get(row['id']), page, say, market)
            lost += miss
            if got:
                good.append(got)
        # 큰 품목이 빠졌으면 세부 품목은 혼자 설 수 있을 때만(상관 기준) 남긴다
        here = {g['id'] for g in good}
        good = [g if g.get('kin') in here or 'kin' not in g else {k: v for k, v in g.items() if k != 'kin'}
                for g in good if g.get('kin', g['id']) in here or g['cos'][0]['r'] >= MIN_R]
        # 자료를 못 찾은 회사가 많으면 우리 쪽이 망가진 것 — 빈 화면으로 덮지 않는다
        if lost*3 > total or not good:
            raise ValueError(f'{market}: 회사 {total}곳 가운데 {lost}곳의 자료를 못 찾음')
        cost = {r['id'] for r in rows if r.get('cost')}
        for g in good:
            if g['id'] in cost:                      # 사 오는 원료 — 금액이 늘면 비용이 느는 것이라 종합에서 뺀다
                g['cost'] = 1
            to = places_of(g, (places or {}).get(g['id']), items[market][g['id']]) if market == 'jp' else []
            if to:
                g['to'] = to
            g['route'] = route(g, market, catalog or {})
        out[market] = sorted(good, key=lambda x: -x['y3'])
        say(f'  {market}: 품목 {len(good)}/{len(rows)}')
    keys = sorted({c['key'] for m in out.values() for i in m for c in i['cos']})
    out['px'], out['amt'] = compare(out, page, weeks, long or {})
    out['co'] = verdicts(out, json.loads(SECTORS.read_text(encoding='utf-8')), rates)
    out['turn'] = turns(out, rates)
    bare = [k for k in keys if k not in out['px'] and not k.startswith('kr:')]
    if len(bare)*3 > len(keys):
        raise ValueError(f'주가를 못 찾은 회사 {len(bare)}/{len(keys)}')
    if bare:
        say('  주가 없음: '+' '.join(bare))
    return out


def main():
    sys.path.insert(0, str(REPO))
    import dest                                   # dest 가 이 파일을 쓰므로 여기서 읽는다
    from realtime.pack import dir_get, load_payload
    page = load_payload((REPO/'index.html').read_text(encoding='utf-8'), dir_get(REPO))
    pairs = json.loads(PAIRS.read_text(encoding='utf-8'))
    items = items_of(pairs)
    # 유럽·일본 수입·동남아를 한 번도 받지 못했을 때도 나머지는 갱신한다
    pairs = {k: v for k, v in pairs.items() if k not in ('ee', 'ei', 'ji', 'sx', 'si', 'kx') or (v and items[k])}
    saved = lambda path: json.loads((REPO/path).read_text(encoding='utf-8')) if (REPO/path).exists() else {}
    catalog = {i['id']: i for path in ('eu-trade', 'japan-imports', 'asean-trade') for i in saved(path+'/catalog.json')}
    long = saved('japan-exports/data/prices.json').get('m', {})
    text = json.dumps(build(pairs, items, page, prices(), long=long, catalog=catalog, places=dest.table(), rates=saved('data/fx_q.json').get('rates')), ensure_ascii=False, separators=(',', ':'))+'\n'
    if not TARGET.exists() or TARGET.read_text(encoding='utf-8') != text:
        temp = TARGET.with_suffix('.tmp')
        temp.write_text(text, encoding='utf-8')
        temp.replace(TARGET)


if __name__ == '__main__':
    main()
