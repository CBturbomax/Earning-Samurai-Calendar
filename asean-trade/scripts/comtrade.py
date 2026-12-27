"""동남아 네 나라가 직접 신고한 월별 수출입 — UN Comtrade 공개 미리보기 API(키 없음). 표준 라이브러리만.

한 번에 500줄까지만 주고 넘치면 조용히 잘린다 → 나라 × 달 × 품목 묶음마다 따로 묻고, 500줄이 차면 실패로 본다.
나라가 새로 내거나 고친 달(getDA 의 lastReleased)만 다시 받는다. 응답에 없는 품목은 빈 칸으로 둔다(0 으로 채우지 않는다).
"""
import datetime as dt
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CELLS, STATE = ROOT/'data'/'cells.json.gz', ROOT/'data'/'asean-status.json'
CATALOG, TARGET = ROOT/'catalog.json', ROOT/'data'/'asean.json'
BASE = 'https://comtradeapi.un.org/public/v1/'
REPORTERS = {'MY': 458, 'ID': 360, 'TH': 764, 'PH': 608}
FLOWS = ('X', 'M', 'RX')
# 어느 나라에서 사 왔는지까지 나눠 받는 상대국(수입만). 품목 뒤에 '@'를 붙여 물으면 '3304@KR' 처럼 나라별로 담긴다
ORIGINS = {'KR': 410, 'JP': 392, 'CN': 156, 'FR': 251, 'US': 842}
SINCE, CAP, PACK, GAP = '2021-01', 500, 160, 1.3


def ask(path, params, tries=5):
    url = BASE+path+'?'+urllib.parse.urlencode(params, safe=',')
    for turn in range(tries):
        time.sleep(GAP)
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'EarningSamurai public statistics tracker', 'Accept': 'application/json'})
            with urllib.request.urlopen(request, timeout=90) as r:
                doc = json.loads(r.read())
            if doc.get('error') or not isinstance(doc.get('data'), list):
                raise ValueError('Comtrade error '+str(doc.get('error'))[:200])
            return doc['data']
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or turn == tries-1:
                raise
            wait = error.headers.get('Retry-After') or ''
            time.sleep(min(90, int(wait) if wait.isdigit() else 8*(turn+1)))
        except (TimeoutError, urllib.error.URLError):
            if turn == tries-1:
                raise
            time.sleep(8*(turn+1))


def released(place, get=ask):
    """{달: 마지막 공개 시각}"""
    out = {}
    for row in get('getDA/C/M/HS', {'reporterCode': REPORTERS[place]}):
        if row['reporterCode'] != REPORTERS[place]:
            raise ValueError('Wrong reporter')
        month = f'{str(row["period"])[:4]}-{str(row["period"])[4:]}'
        if month >= SINCE:
            out[month] = row['lastReleased']
    if not out:
        raise ValueError('No published month')
    return out


def month_cells(place, month, codes, get=ask):
    """한 나라 한 달 {품목: {X·M·RX: 달러}}, '@' 를 붙인 품목은 {품목@나라: {M: 달러}}"""
    out, names = {}, {v: k for k, v in ORIGINS.items()}
    world, split = [c for c in codes if '@' not in c], [c[:-1] for c in codes if c.endswith('@')]
    packs = [(world[i:i+PACK], FLOWS, [0]) for i in range(0, len(world), PACK)]
    wide = (CAP-1)//len(ORIGINS)
    packs += [(split[i:i+wide], ('M',), list(ORIGINS.values())) for i in range(0, len(split), wide)]
    for part, flows, partners in packs:
        rows = get('preview/C/M/HS', {'reporterCode': REPORTERS[place], 'period': month.replace('-', ''), 'cmdCode': ','.join(part), 'flowCode': ','.join(flows),
                                      'partnerCode': ','.join(map(str, partners)), 'partner2Code': 0, 'customsCode': 'C00', 'motCode': 0})
        if len(rows) >= CAP:
            raise ValueError('Comtrade answer truncated')
        for row in rows:
            code, flow, value, partner = row['cmdCode'], row['flowCode'], row['primaryValue'], row['partnerCode']
            if row['reporterCode'] != REPORTERS[place] or str(row['period']) != month.replace('-', '') or partner not in partners or code not in part or flow not in flows:
                raise ValueError('Unexpected Comtrade row')
            key = code if partner == 0 else f'{code}@{names[partner]}'
            if not isinstance(value, (int, float)) or value < 0 or flow in out.get(key, {}):
                raise ValueError('Invalid or duplicate Comtrade value')
            out.setdefault(key, {})[flow] = round(value)
    return out


def refresh(have, codes, limit, get=ask, say=print, clock=time.monotonic):
    """have = {나라: {달: {'at': 공개 시각, 'codes': 물어본 품목, 'v': 값}}} 를 제자리에서 채운다. limit 초가 지나면 다음 실행에 맡긴다."""
    start, left, bad = clock(), 0, {}
    todo = []
    for place in REPORTERS:
        try:
            dates = released(place, get)
        except Exception as error:
            bad[place] = f'{type(error).__name__} {str(error)[:120]}'
            continue
        mine = have.setdefault(place, {})
        for month, at in dates.items():
            old = mine.get(month)
            if not old or old['at'] != at or not set(codes) <= set(old['codes']):
                todo.append((month, place, at))
    for month, place, at in sorted(todo, reverse=True):
        if clock()-start > limit or place in bad:
            left += 1
            continue
        try:
            old = have[place].get(month)
            # 나라가 고쳐 내지 않은 달은 새로 더한 품목만 묻는다
            keep = old if old and old['at'] == at else {'codes': [], 'v': {}}
            got = month_cells(place, month, [c for c in codes if c not in keep['codes']], get)
            if not got and not keep['v']:
                raise ValueError('Empty month '+month)
            have[place][month] = {'at': at, 'codes': codes, 'v': {**keep['v'], **got}}
        except Exception as error:
            bad[place] = f'{type(error).__name__} {str(error)[:120]}'
            left += 1
    say(f'  받은 달 {len(todo)-left} · 남은 달 {left}'+''.join(f' · {k} {v}' for k, v in bad.items()))
    return left, bad


def load():
    if not CELLS.exists():
        return {}
    doc = json.loads(gzip.decompress(CELLS.read_bytes()))
    return {p: {m: {'at': c['at'], 'codes': doc['asked'][c['ask']], 'v': c['v']} for m, c in ms.items()} for p, ms in doc['cells'].items()}


def save(have):
    asked = []
    cells = {}
    for place, months in have.items():
        for month, cell in sorted(months.items()):
            if cell['codes'] not in asked:
                asked.append(cell['codes'])
            cells.setdefault(place, {})[month] = {'at': cell['at'], 'ask': asked.index(cell['codes']), 'v': cell['v']}
    CELLS.parent.mkdir(exist_ok=True)
    CELLS.write_bytes(gzip.compress(json.dumps({'asked': asked, 'cells': cells}, separators=(',', ':'), sort_keys=True).encode(), 9, mtime=0))


def value(cell, code, flow, place, month):
    """수출은 재수출까지 더한 총수출. 말레이시아는 2025년부터 재수출을 총수출에 한 번 더 얹어 내서 한 번 뺀다."""
    got = cell['v'].get(code, {})
    total = got.get('X' if flow == 'export' else 'M')
    if total is None or flow == 'import' or place != 'MY' or month < '2025-01':
        return total
    left = total-got.get('RX', 0)
    return left if left > 0 else None


def series(item, have):
    """품목 하나의 {달: 달러}. 나라나 코드가 하나라도 빈 달은 비운다 — 덜 모인 합을 싣지 않는다."""
    out = {}
    months = set.intersection(*(set(have.get(p, {})) for p in item['places']))
    for month in sorted(months):
        parts = [value(have[p][month], c+('@'+item['origin'] if item.get('origin') else ''), item['flow'], p, month) for p in item['places'] for c in item['codes']]
        if None not in parts:
            out[month] = sum(parts)
    return out


def snapshot(catalog, have):
    items, bad = [], []
    for item in catalog:
        values = series(item, have)
        if len(values) < 48:
            bad.append(item['id'])
        else:
            items.append({'id': item['id'], 'values': values})
    if not items or len(bad)*10 > len(catalog):
        raise ValueError('Items incomplete: '+' '.join(bad[:8]))
    if bad:
        print('  자료 부족:', ' '.join(bad))
    return {'latestMonth': max(max(i['values']) for i in items), 'unit': 'USD', 'adjustment': 'none', 'classification': 'HS', 'source': 'https://comtradeplus.un.org/', 'items': items}


def main():
    codes = sorted(set((ROOT/'codes.txt').read_text().split()) | {c+'@' for c in (ROOT/'origins.txt').read_text().split()})
    have = load()
    left, bad = refresh(have, codes, int(sys.argv[1]) if len(sys.argv) > 1 else 900)
    save(have)
    status = {'ok': not bad, 'left': left, 'checkedAt': dt.datetime.now(dt.timezone.utc).isoformat(), **({'error': bad} if bad else {})}
    try:
        if CATALOG.exists():
            doc = snapshot(json.loads(CATALOG.read_text(encoding='utf-8')), have)
            TARGET.write_text(json.dumps(doc, separators=(',', ':'))+'\n')
            status['latestMonth'] = doc['latestMonth']
    except ValueError as error:
        status.update(ok=False, error=str(error))
    STATE.write_text(json.dumps(status, ensure_ascii=False)+'\n')
    if not status['ok']:
        sys.exit(f'실패: {status["error"]}')


if __name__ == '__main__':
    main()
