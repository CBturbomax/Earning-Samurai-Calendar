"""「관련 종목」 회사의 5년치 월말 주가. 분기 전년비로 수출입·매출과 견주려면 2년 주봉(data/px_s*.json)으로는 짧다.

scrape_px.py 와 같은 야후 차트 API·같은 분할 바로잡기를 쓴다. 회사마다 하루 한 번, 한 번 돌 때 SECS 초까지만 — 못 받은 회사는 앞의 값을 그대로 두고 다음 실행이 잇는다.
data/prices.json  {"seen": {열쇠: 받은 날}, "m": {열쇠: [첫 달, [월말 종가…]]}}   주인은 japan-exports.yml
"""
import datetime as dt
import json
import sys
import time
import urllib.error

import insight

OUT = insight.REPO/'japan-exports'/'data'/'prices.json'
FIRST, SECS, SLEEP = '2021-01', 200, .25
# 유럽 거래소 표시와 코스닥은 열쇠만으로 알 수 없다
EU = {'IFX': 'DE', 'BEI': 'DE', 'SRT3': 'DE', 'PUM': 'DE', 'ADS': 'DE', 'PRY': 'MI', 'ABBN': 'SW',
      **{c: 'PA' for c in ('MC', 'RMS', 'KER', 'OR', 'ITP', 'STMPA', 'NEX')}}
KOSDAQ = {'257720', '041830', '145020', '214150', '086900', '214450', '241710', '251970', '099190'}
MONEY = {'us': 'USD', 'jp': 'JPY', 'hk': 'HKD', 'kr': 'KRW', 'eu': 'EUR'}


def symbol(key):
    market, _, code = key.partition(':')
    if market == 'eu':
        return f'{code}.{EU[code]}' if code in EU else None
    return {'us': code.replace('.', '-'), 'jp': code+'.T', 'hk': code.lstrip('0').zfill(4)+'.HK',
            'kr': code+('.KQ' if code in KOSDAQ else '.KS')}.get(market)


def money(key):
    return 'CHF' if key == 'eu:ABBN' else MONEY[key[:2]]


def closes(result, currency):
    """월봉 → [첫 달, [종가…]]. 통화가 다르면 다른 종목이 온 것이라 버린다."""
    meta = result.get('meta') or {}
    if meta.get('currency') != currency:
        return None
    quote = ((result.get('indicators') or {}).get('quote') or [{}])[0].get('close') or []
    zone, table = meta.get('gmtoffset') or 0, {}
    for at, close in zip(result.get('timestamp') or [], quote):
        if close:                                # 이번 달은 월봉과 오늘 시세 두 줄로 온다 — 뒤의 것이 남는다
            table[f'{dt.datetime.fromtimestamp(at+zone, dt.timezone.utc):%Y-%m}'] = float(f'{close:.4g}')
    return insight.row_of({m: v for m, v in table.items() if m >= FIRST})


def collect(say=print, secs=SECS):
    sys.path.insert(0, str(insight.REPO))
    import scrape_px as px
    db = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {'seen': {}, 'm': {}}
    pairs = json.loads(insight.PAIRS.read_text(encoding='utf-8'))
    keys, today = {c['key'] for rows in pairs.values() for r in rows for c in r['cos']}, f'{dt.datetime.now(dt.timezone.utc):%Y-%m-%d}'
    todo = sorted((k for k in keys if db['seen'].get(k) != today), key=lambda k: (db['seen'].get(k, ''), k))
    start, got, blocked = time.time(), 0, 0
    since = int(dt.datetime(2020, 12, 25, tzinfo=dt.timezone.utc).timestamp())
    for key in todo:
        if time.time()-start > secs or blocked >= 4:
            break
        name = symbol(key)
        if not name:
            say(f'  ! {key} 거래소를 모름')
            continue
        try:
            base = f'https://query1.finance.yahoo.com/v8/finance/chart/{name}'
            chart = px.get(f'{base}?period1={since}&period2={int(time.time())}&interval=1mo&events=div%2Csplits')
            px.repair(key, base, chart, {})
            row, blocked = closes(px.res(chart), money(key)), 0
        except urllib.error.HTTPError as error:
            say(f'  ! {key} HTTP {error.code}')
            blocked += error.code in (401, 403, 429)
            if error.code == 404:
                db['seen'][key] = today
            continue
        except Exception as error:               # noqa: BLE001 — 한 회사 때문에 멈추지 않는다
            say(f'  ! {key} {error!r}'[:120])
            continue
        db['seen'][key] = today
        if row:
            db['m'][key], got = row, got+1
        else:
            say(f'  ! {key} 월봉이 없거나 통화가 다름')
        time.sleep(SLEEP)
    db = {part: {k: db[part][k] for k in sorted(db[part]) if k in keys} for part in ('seen', 'm')}
    OUT.write_text(json.dumps(db, separators=(',', ':'))+'\n', encoding='utf-8')
    say(f'월말 주가: 이번 {got} · 전체 {len(db["m"])}/{len(keys)} · 남은 것 {sum(db["seen"].get(k) != today for k in keys)}')


if __name__ == '__main__':
    collect()
