"""일본 월별 수입 — 재무성 무역통계(e-Stat) 品別国別表 가운데 고른 품목만. 표준 라이브러리만.

japan-imports/catalog.json 의 품목(HS × 원산지)을 data/imports.json 에 월별 천 엔으로 적는다.
원산지가 WORLD 면 세계 합계 파일, 나라면 국가별 파일을 읽는다. 국가별 파일에는 일부 세번이 통째로 빠져 있어
그 품목의 나라 합이 세계 합계의 98%에 못 미치면 싣지 않는다(반쪽 숫자를 내지 않는다).
"""
import csv
import datetime as dt
import hashlib
import html
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collect import BASE, MONTHS, fetch, links_in

DATA = Path(__file__).resolve().parents[1]/'data'
CATALOG = Path(__file__).resolve().parents[2]/'japan-imports'/'catalog.json'
NATIONAL, COUNTRY = ('000001013183', '000001013185'), ('000001013180', '000001013182')
YEARS = 7


def listing(year=None, month=None, country=False):
    one, two = COUNTRY if country else NATIONAL
    url = BASE+f'&tclass1={one}&tclass2={two}'
    if year:
        url += f'&year={year}0'
    if month:
        url += '&month='+['110103', '120406', '230709', '241012'][(month-1)//3]+f'{month:02}'
    return fetch(url).decode('utf-8')


def parse(text, year, through, wanted, country):
    """{(나라 또는 WORLD, 고른 코드): [달마다 천 엔]}. 수입 자료가 아니면 멈춘다."""
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    need = {'HS', 'Year', 'Exp or Imp'} | {'Value-'+m for m in MONTHS[:through]} | ({'Country'} if country else set())
    if not reader.fieldnames or not need <= set(reader.fieldnames) or not country and 'Country' in reader.fieldnames:
        raise ValueError('Invalid import CSV header')
    out, seen = {}, set()
    for row in reader:
        if row['Exp or Imp'] != '2' or int(row['Year']) != year:
            raise ValueError('Wrong direction or year')
        code = row['HS'].strip("' ")
        place = row['Country'].strip() if country else 'WORLD'
        if (code, place) in seen:
            raise ValueError('Duplicate import row')
        seen.add((code, place))
        for width in range(2, 10):
            if code[:width] not in wanted:
                continue
            line = out.setdefault((place, code[:width]), [0]*through)
            for i, m in enumerate(MONTHS[:through]):
                value = row['Value-'+m].strip()
                if not value.isdigit():
                    raise ValueError('Missing import value')
                line[i] += int(value)
    if not seen:
        raise ValueError('Empty import CSV')
    return out


def year_values(year, through, wanted, pages=listing, get=fetch):
    links = links_in(pages(year, through))
    if len(links) != 1:
        raise ValueError(f'{year}: expected one national import CSV, got {[l["label"][:60] for l in links][:4]}')
    out = parse(get(links[0]['url']).decode('utf-8-sig'), year, through, wanted, False)
    parts = links_in(pages(year, through, True))
    if not parts:
        raise ValueError(f'{year}: no country import CSV')
    with ThreadPoolExecutor(3) as pool:
        for got in pool.map(lambda l: parse(get(l['url']).decode('utf-8-sig'), year, through, wanted, True), parts):
            for key, line in got.items():
                have = out.get(key)
                out[key] = [a+b for a, b in zip(have, line)] if have else line
    return {f'{p}|{c}': line for (p, c), line in out.items()}


def series(item, years):
    """품목 하나의 {달: 천 엔}. 국가별 합이 세계 합계에 못 미치는 코드가 있으면 빈 것."""
    out = {}
    for year, (through, cells) in sorted(years.items()):
        for code in item['codes']:
            world = cells.get('WORLD|'+code, [0]*through)
            if item['partner'] != 'WORLD':
                whole = [sum(line[i] for key, line in cells.items() if key.endswith('|'+code) and not key.startswith('WORLD|')) for i in range(through)]
                if sum(whole) < sum(world)*.98:
                    return {}
            for place in item['partner'].split('+'):
                for i, value in enumerate(cells.get(f'{place}|{code}', [0]*through)):
                    month = f'{year}-{i+1:02d}'
                    out[month] = out.get(month, 0)+value
    return out


def latest():
    found = re.findall(r'year=(\d{4})0(?:&amp;|&).*?month=(\d{8})', html.unescape(listing()))
    if not found:
        raise ValueError('No import publication period')
    return max((int(y), int(m[-2:])) for y, m in found)


def collect(now=None):
    """하루 네 번쯤. 지난해보다 앞선 해는 받아 둔 것을 쓴다. 실패하면 받아 둔 자료를 그대로 둔다."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if not CATALOG.exists():
        return
    catalog = json.loads(CATALOG.read_text(encoding='utf-8'))
    wanted = {c for i in catalog for c in i['codes']}
    places = {p for i in catalog for p in i['partner'].split('+')}
    sign = hashlib.sha256(json.dumps([sorted(wanted), sorted(places)]).encode()).hexdigest()[:16]
    target, state, kept = DATA/'imports.json', DATA/'imports-status.json', DATA/'imports-years.json'
    if target.exists() and state.exists():
        seen = json.loads(state.read_text())
        if seen.get('ok') and seen.get('sign') == sign and now-dt.datetime.fromisoformat(seen['checkedAt']) < dt.timedelta(hours=5) \
                and seen.get('items') == len(catalog):
            return
    status = {'ok': False, 'checkedAt': now.isoformat(), 'sign': sign, 'items': len(catalog)}
    try:
        year, month = latest()
        old = json.loads(kept.read_text()) if kept.exists() else {}
        years = {int(y): v for y, v in old.get('years', {}).items()} if old.get('sign') == sign else {}
        for y in range(year-YEARS+1, year+1):
            if y >= year-1 or y not in years:
                years[y] = [month if y == year else 12, year_values(y, month if y == year else 12, wanted)]
        years = {y: v for y, v in years.items() if y > year-YEARS}
        items = []
        for item in catalog:
            values = series(item, years)
            if len(values) >= 60 and sum(1 for m in list(sorted(values))[-24:] if values[m]) == 24:
                items.append({'id': item['id'], 'values': values})
            else:
                print('  일본 수입 — 자료가 모자라 뺌:', item['id'], item['name'])
        if len(items)*2 < len(catalog):
            raise ValueError('Import items incomplete')
        doc = {'latestMonth': f'{year}-{month:02d}', 'unit': '1000 JPY', 'adjustment': 'none', 'classification': 'HS', 'source': 'https://www.customs.go.jp/toukei/info/', 'items': items}
        if target.exists() and json.loads(target.read_text())['latestMonth'] > doc['latestMonth']:
            raise ValueError('Import month moved backward')
        target.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
        # 해마다 받아 둔 칸 — 쓰는 나라와 세계 합계, 나라 합 확인에 쓸 「그 밖」 합만 남긴다
        slim = {}
        for y, (through, cells) in years.items():
            rest, out = {}, {}
            for key, line in cells.items():
                place, code = key.split('|')
                if place == 'WORLD' or place in places:
                    out[key] = line
                else:
                    rest[code] = [a+b for a, b in zip(rest.get(code, [0]*through), line)]
            slim[y] = [through, {**out, **{f'REST|{c}': line for c, line in rest.items()}}]
        kept.write_text(json.dumps({'sign': sign, 'years': slim}, separators=(',', ':'))+'\n')
        status.update(ok=True, latestMonth=doc['latestMonth'])
        print('일본 수입', len(items), '품목', doc['latestMonth'])
    except Exception as error:
        status['error'] = type(error).__name__
        print('일본 수입 수집 실패', type(error).__name__, str(error)[:400])
    state.write_text(json.dumps(status)+'\n')
