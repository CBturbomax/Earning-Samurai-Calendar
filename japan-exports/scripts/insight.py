"""수출입 화면 맨 위 「주목 종목」 — 품목 통계와 그 품목을 파는 회사의 분기 매출이 같이 움직였는지 매번 다시 잰다.

짝(insight_pairs.json)은 사업 근거로 사람이 고르고, 숫자와 합격 여부는 전부 여기서 계산한다.
  품목  japan-exports/data(주요 49개 + 신고가 목록 + watch) · us-trade/data(같음)
  회사  다 만들어진 index.html 의 실적 자료(realtime/pack.load_payload — 조각 판이어도 똑같이 읽는다)
결과는 japan-exports/data/insight.json 한 장(jp 일본 수출 · ex 미국 수출 · im 미국 수입). 주인은 japan-exports.yml.
기준: 분기 전년비 10쌍 이상 · 상관 0.6 이상 · 방향 일치 60% 이상 · 품목 1%p 에 매출 0.2%p 이상.
"""
import json
import re
import statistics as st
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PAIRS = Path(__file__).with_name('insight_pairs.json')
TARGET = REPO/'japan-exports'/'data'/'insight.json'
MIN_N, MIN_R, MIN_HIT, MIN_BETA, STALE = 10, .6, .6, .2, 3


def codes(market):
    """수집기가 신고가 여부와 상관없이 늘 남겨 둘 품목 코드."""
    return {p['id'].removeprefix(market) for p in json.loads(PAIRS.read_text(encoding='utf-8'))[market]}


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
    """(상관, 견준 분기 수, 방향이 같았던 비율, 매출 민감도). 못 재면 None."""
    ts = [t for t in item if t+lag in sales]
    if len(ts) < MIN_N:
        return None
    a, b = [item[t] for t in ts], [sales[t+lag] for t in ts]
    if not st.pstdev(a) or not st.pstdev(b):
        return None
    r = st.correlation(a, b)
    return r, len(ts), sum((x > 0) == (y > 0) for x, y in zip(a, b))/len(ts), r*st.pstdev(b)/st.pstdev(a)


def sales_of(page, key, name):
    """회사 한 곳의 분기 매출 — '전체', 사업부 이름, '지역:이름'. 없으면 None."""
    if name == '전체':
        points, column = (page['fin'].get(key) or {}).get('points') or [], 1
    else:
        block = page['geo' if name.startswith('지역:') else 'seg'].get(key) or {}
        names, name = block.get('names') or [], name.removeprefix('지역:')
        if name not in names:
            return None
        points, column = block['pts'], names.index(name)+1
    return {index(p[0]): p[column] for p in points if index(p[0]) and len(p) > column and p[column]} or None


def span(months, latest):
    """최근 석 달과 진행 중인 분기의 전년비(%)."""
    def grow(keys):
        now, old = [months.get(k) for k in keys], [months.get(f'{int(k[:4])-1}{k[4:]}') for k in keys]
        return None if None in now or None in old or not sum(old) else round((sum(now)/sum(old)-1)*100)
    year, month = int(latest[:4]), int(latest[5:])
    back = [divmod(year*12+month-1-i, 12) for i in (2, 1, 0)]
    first = (month-1)//3*3+1
    return grow([f'{y}-{m+1:02d}' for y, m in back]), grow([f'{year}-{m:02d}' for m in range(first, month+1)]), year*4+(month-1)//3


def measure(pair, months, latest, page):
    """짝 하나를 잰다. 돌려주는 것: (화면에 실을 것 또는 None, 까닭)."""
    sales = sales_of(page, pair['key'], pair['sales'])
    if months is None:
        return None, '품목 없음'
    if not sales:
        return None, '매출 없음'
    item, comp = yoy(quarters(months)), yoy(sales)
    found = fit(item, comp, pair['lag'])
    if not found:
        return None, '견줄 분기 부족'
    y3, now, quarter = span(months, latest)
    if y3 is None:
        return None, '최근 석 달 없음'
    if max(comp) < quarter-STALE:
        return None, '매출이 멈춤'
    r, n, hit, beta = found
    if r < MIN_R or hit < MIN_HIT or beta < MIN_BETA:
        return None, f'기준 미달 r{r:.2f} 방향{hit:.0%} 민감도{beta:.2f}'
    show = min(item)
    return dict(id=pair['id'], name=pair['name'], co=pair['co'], key=pair['key'],
                sales=pair['sales'].removeprefix('지역:') if pair['sales'] != '전체' else '',
                lag=pair['lag'], r=round(r, 2), n=n, y3=y3, now=[label(quarter), now],
                item={label(t): round(v*100) for t, v in sorted(item.items())},
                comp={label(t): round(v*100) for t, v in sorted(comp.items()) if t >= show}), ''


def items_of():
    """화면별 품목 월별 값 {짝의 id: {달: 값}} 과 최신 달."""
    read = lambda path: json.loads((REPO/path).read_text(encoding='utf-8'))
    main, hits = read('japan-exports/data/main.json'), read('japan-exports/data/discovery.json')
    jp = {i['code']: i['values'] for i in hits['items']+hits.get('watch', [])}
    jp.update({i['id']: dict(zip(main['months'], i['value'])) for i in main['items']})
    trade, found = read('us-trade/data/trade.json'), read('us-trade/data/discovery.json')
    flow = {'export': 'ex', 'import': 'im'}
    us = {flow[i['flow']]+i['code']: i['values'] for i in found['items']+found.get('watch', [])}
    values = {i['id']: i['values'] for i in trade['items']}
    for i in read('us-trade/catalog.json'):
        if len(i['codes']) == 1:
            us[flow[i['flow']]+i['codes'][0]] = values[i['id']]
    # 발표월이 어긋나면 품목마다 가진 마지막 달로 잰다
    return {'jp': jp, 'ex': us, 'im': us}


def build(pairs, items, page, say=print):
    out = {}
    for market, rows in pairs.items():
        good, lost = [], 0
        for pair in rows:
            months = items[market].get(pair['id'])
            row, why = measure(pair, months, max(months) if months else '', page)
            if row:
                good.append(dict(row, month=max(months)))
            else:
                lost += not why.startswith('기준')
                say(f'  {market} {pair["name"]} → {pair["co"]}: {why}')
        # 자료를 못 찾은 짝이 많으면 우리 쪽이 망가진 것 — 빈 화면으로 덮지 않는다
        if lost*3 > len(rows) or not good:
            raise ValueError(f'{market}: 짝 {len(rows)}개 가운데 {lost}개의 자료를 못 찾음')
        out[market] = sorted(good, key=lambda x: -x['y3'])
        say(f'  {market}: {len(good)}/{len(rows)}')
    return out


def main():
    sys.path.insert(0, str(REPO))
    from realtime.pack import dir_get, load_payload
    page = load_payload((REPO/'index.html').read_text(encoding='utf-8'), dir_get(REPO))
    text = json.dumps(build(json.loads(PAIRS.read_text(encoding='utf-8')), items_of(), page), ensure_ascii=False, separators=(',', ':'))+'\n'
    if not TARGET.exists() or TARGET.read_text(encoding='utf-8') != text:
        temp = TARGET.with_suffix('.tmp')
        temp.write_text(text, encoding='utf-8')
        temp.replace(TARGET)


if __name__ == '__main__':
    main()
