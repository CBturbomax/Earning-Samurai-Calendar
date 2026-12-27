"""유럽(EU) 월별 수출입 — Eurostat Comext 공식 API. 표준 라이브러리만.

값은 유로. 없는 달은 빈 칸으로 둔다(0 으로 채우지 않는다) — 나라마다 발표가 달라 최신 달은 몇 나라가 비어 있다.
"""
import datetime as dt
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]/'data'
API = 'https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409'
START = '2020-01'
CATALOG = Path(__file__).resolve().parents[2]/'eu-trade'/'catalog.json'
FLOWS = {'import': 1, 'export': 2}
UNION = 'EU27_2020'
MEMBERS = 'AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK'.split()
LARGE = 'DE FR IT NL BE ES IE PL'.split()


def address(reporters, partners, products, flow, since=START):
    return API+'?'+urllib.parse.urlencode(
        [('format', 'JSON'), ('freq', 'M'), ('flow', flow), ('indicators', 'VALUE_IN_EUROS'), ('sinceTimePeriod', since)]
        + [('reporter', r) for r in reporters]+[('partner', p) for p in partners]+[('product', p) for p in products])


def parse(doc):
    """JSON-stat → {(신고국, 상대, 품목): {달: 유로}}. 값이 실린 칸만 담는다."""
    if doc.get('id') != ['freq', 'reporter', 'partner', 'product', 'flow', 'indicators', 'time']:
        raise ValueError('Unexpected Comext dimensions')
    axes = []
    for name, size in zip(doc['id'], doc['size']):
        index = doc['dimension'][name]['category']['index']
        if sorted(index.values()) != list(range(size)):
            raise ValueError(f'Unexpected Comext index: {name}')
        axes.append(sorted(index, key=index.get))
    out = {}
    for spot, value in doc['value'].items():
        rest, at = int(spot), []
        for size in reversed(doc['size']):
            at.append(rest % size)
            rest //= size
        if rest or not isinstance(value, (int, float)) or value < 0:
            raise ValueError('Invalid Comext cell')
        _, reporter, partner, product, _, _, month = (axis[i] for axis, i in zip(axes, reversed(at)))
        out.setdefault((reporter, partner, product), {})[month] = value
    return out


def fetch(url, tries=3):
    for turn in range(tries):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'EarningSamurai public statistics tracker', 'Accept': 'application/json'})
            with urllib.request.urlopen(request, timeout=90) as r:
                return json.loads(r.read())
        except Exception:
            if turn == tries-1:
                raise
            time.sleep(5*(turn+1))


def full_months(rows):
    """유럽연합 합계를 믿을 수 있는 달 — 큰 나라가 다 냈고 27개국 가운데 25곳 이상이 낸 달만."""
    out = {}
    for (reporter, _, _), values in rows.items():
        for month in values:
            out.setdefault(month, set()).add(reporter)
    return {m for m, who in out.items() if set(LARGE) <= who and len(who) >= 25}


def series(item, rows, full):
    """품목 하나의 {달: 유로}. 신고국이 하나라도 빠진 달, 합계가 덜 모인 달은 버린다."""
    out = {}
    for reporter in item['reporters']:
        own = {}
        for origin in item['partner'].split('+'):
            for code in item['codes']:
                for month, value in rows.get((reporter, origin, code), {}).items():
                    own[month] = own.get(month, 0)+value
        if reporter == UNION:
            own = {m: v for m, v in own.items() if m in full[item['flow']]}
        out = {m: out[m]+v for m, v in own.items() if m in out} if out else own
        if not out:
            return {}
    last = max(out)
    keys = []
    year, month = int(last[:4]), int(last[5:])
    while f'{year}-{month:02d}' in out:      # 뒤에서부터 끊기지 않고 이어지는 달만
        keys.append(f'{year}-{month:02d}')
        year, month = (year, month-1) if month > 1 else (year-1, 12)
    return {m: out[m] for m in reversed(keys)}


def snapshot(catalog, get=fetch):
    full, rows = {}, {}
    for flow, code in FLOWS.items():
        full[flow] = full_months(parse(get(address(MEMBERS, ['WORLD'], ['8708'], code))))
        if len(full[flow]) < 60:
            raise ValueError('Comext reporters incomplete')
    asks = {}
    for item in catalog:
        for reporter in item['reporters']:
            for origin in item['partner'].split('+'):
                asks.setdefault((item['flow'], origin, reporter), set()).update(item['codes'])
    found = {flow: {} for flow in FLOWS}
    jobs = [(flow, partner, reporter, sorted(codes)[i:i+40]) for (flow, partner, reporter), codes in sorted(asks.items())
            for i in range(0, len(codes), 40)]
    with ThreadPoolExecutor(3) as pool:      # 저장이 늦으면 다른 수집기의 커밋과 부딪친다 — 1~2분 안에 끝낸다
        for job, got in zip(jobs, pool.map(lambda j: parse(get(address([j[2]], [j[1]], j[3], FLOWS[j[0]]))), jobs)):
            found[job[0]].update(got)
    items, bad = [], []
    for item in catalog:
        values = series(item, found[item['flow']], full)
        if len(values) < 60:
            bad.append(item['id'])
        else:
            items.append({'id': item['id'], 'values': {m: round(v) for m, v in values.items()}})
    if len(bad)*10 > len(catalog):
        raise ValueError('Comext items incomplete: '+' '.join(bad[:8]))
    if bad:
        print('  유럽 자료 부족:', ' '.join(bad))
    return {'latestMonth': max(max(i['values']) for i in items), 'unit': 'EUR', 'adjustment': 'none',
            'classification': 'HS', 'source': API, 'items': items}


def collect(now=None):
    """세 시간에 한 번. 실패하면 받아 둔 자료를 그대로 두고 상태에만 적는다."""
    now = now or dt.datetime.now(dt.timezone.utc)
    target, state = DATA/'eu.json', DATA/'eu-status.json'
    if target.exists() and state.exists():
        seen = json.loads(state.read_text())
        if seen.get('ok') and now-dt.datetime.fromisoformat(seen['checkedAt']) < dt.timedelta(hours=3) \
                and {i['id'] for i in json.loads(target.read_text())['items']} >= {i['id'] for i in json.loads(CATALOG.read_text(encoding='utf-8'))}:
            return
    status = {'ok': False, 'checkedAt': now.isoformat()}
    try:
        doc = snapshot(json.loads(CATALOG.read_text(encoding='utf-8')))
        if target.exists() and json.loads(target.read_text())['latestMonth'] > doc['latestMonth']:
            raise ValueError('Comext month moved backward')
        target.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
        status.update(ok=True, latestMonth=doc['latestMonth'])
        print('유럽', len(doc['items']), '품목', doc['latestMonth'])
    except Exception as error:
        status['error'] = type(error).__name__
        print('유럽 수집 실패', type(error).__name__, str(error)[:200])
    state.write_text(json.dumps(status)+'\n')
