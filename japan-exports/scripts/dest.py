"""일본 수출 품목의 행선지별 금액 — 「어느 나라로 나가도 잘 팔리는가」를 본다. 재무성 품별국별표(e-Stat CSV), collect.py 와 같은 곳.

data/dest.json {"sign","latestMonth","years":{해:[마지막 달, {품목: {행선지: [열두 달]}}]}}  천 엔. 지난해보다 앞선 해는 받아 둔 것을 쓴다.
"""
import csv
import hashlib
import html
import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import collect as jp
import insight

OUT = jp.ROOT/'data'/'dest.json'
YEARS, SECS = 5, 420
PLACES = {'미국': ('304',), '중국': ('105',), '동남아': ('110', '111', '112', '113', '117', '118', '120'),
          '유럽': ('202', '203', '204', '205', '206', '207', '208', '209', '210', '213', '215', '217', '218', '220', '223', '225', '227', '230', '231', '245')}
WHERE = {code: name for name, codes in PLACES.items() for code in codes}


def wanted():
    """{품목 id: 코드 앞자리들}."""
    main = {i[0]: i[3] for i in jp.ITEMS}
    return {r['id']: r.get('codes') or main.get(r['id']) or [r['id']] for r in json.loads(insight.PAIRS.read_text(encoding='utf-8'))['jp']}


def parse(text, year, through, items):
    """CSV 한 장 → {품목: {행선지: [달…]}}. 행선지 '전체' 는 나라를 가리지 않은 합."""
    reader, out = csv.DictReader(io.StringIO(text.lstrip('\ufeff'))), {}
    fields = ['Value-'+m for m in jp.MONTHS[:through]]
    if not reader.fieldnames or not {'HS', 'Year', 'Country', *fields} <= set(reader.fieldnames):
        raise ValueError('Invalid country CSV header')
    starts = {}
    for name, codes in items.items():
        for code in codes:
            starts.setdefault(code, []).append(name)
    widths = sorted({len(c) for c in starts})
    for row in reader:
        if int(row['Year']) != year:
            raise ValueError('Wrong year')
        hs = row['HS'].strip("' ")
        for name in {n for w in widths for n in starts.get(hs[:w], ())}:
            for place in ('전체', WHERE.get(row['Country'].strip())):
                if place:
                    line = out.setdefault(name, {}).setdefault(place, [0]*through)
                    for i, f in enumerate(fields):
                        line[i] += int(row[f])
    return out


def year_values(year, through, items):
    _, page = jp.listing(year, through, True)
    metas = jp.links_in(page)
    if len(metas) < len(jp.SECTIONS):
        raise ValueError(f'{year}: 품별국별표가 모자람({len(metas)})')
    out = {}

    def one(meta):
        path = jp.ROOT/'raw'/f"{meta['id']}.csv"      # 같은 실행에서 collect.py 가 받아 둔 것
        return path.read_bytes() if path.exists() else jp.fetch(meta['url'])
    with ThreadPoolExecutor(max_workers=3) as pool:
        for blob in pool.map(one, metas):
            for name, places in parse(blob.decode('utf-8-sig'), year, through, items).items():
                mine = out.setdefault(name, {})
                for place, line in places.items():
                    mine[place] = [a+b for a, b in zip(mine.get(place, [0]*through), line)]
    return out


def table():
    """{품목: {행선지: {달: 천 엔}}}. 한 번도 못 받았으면 빈 것."""
    if not OUT.exists():
        return {}
    out = {}
    for year, (_, items) in json.loads(OUT.read_text(encoding='utf-8'))['years'].items():
        for name, places in items.items():
            for place, line in places.items():
                out.setdefault(name, {}).setdefault(place, {}).update({f'{year}-{i:02d}': v for i, v in enumerate(line, 1)})
    return out


def collect(say=print, secs=SECS):
    items, start = wanted(), time.time()
    sign = hashlib.sha256(json.dumps(sorted(items.items())).encode()).hexdigest()[:16]
    old = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    _, page = jp.listing()
    year, month = max((int(y), int(m[-2:])) for y, m in re.findall(r'year=(\d{4})0(?:&amp;|&).*?month=(\d{8})', html.unescape(page)))
    latest = f'{year}-{month:02d}'
    years = old.get('years', {}) if old.get('sign') == sign else {}
    if old.get('sign') == sign and old.get('latestMonth') == latest and len(years) == YEARS:
        return
    for y in range(year, year-YEARS, -1):            # 새 해부터 — 시간이 모자라면 다음 실행이 옛 해를 잇는다
        if str(y) in years and (y < year-1 or old.get('latestMonth') == latest):
            continue
        if time.time()-start > secs:
            break
        years[str(y)] = [month if y == year else 12, year_values(y, month if y == year else 12, items)]
    keep = {y: years[y] for y in sorted(years) if int(y) > year-YEARS}
    OUT.write_text(json.dumps({'sign': sign, 'latestMonth': latest, 'years': keep}, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
    say(f'일본 수출 행선지: {len(keep)}/{YEARS}해 · 품목 {len(table())}/{len(items)} · {time.time()-start:.0f}초')


if __name__ == '__main__':
    collect()
