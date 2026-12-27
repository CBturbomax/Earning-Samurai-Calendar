"""동남아 다섯 나라가 직접 신고한 월별 수출입 — UN Comtrade 공개 미리보기 API(키 없음). 표준 라이브러리만.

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
CELLS, STATE = ROOT/'data'/'cells.json.gz', ROOT/'data'/'status.json'
BASE = 'https://comtradeapi.un.org/public/v1/'
REPORTERS = {'MY': 458, 'TH': 764, 'ID': 360, 'PH': 608, 'SG': 702}
FLOWS = ('X', 'M', 'RX')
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
    """한 나라 한 달 {품목: {X·M·RX: 달러}}"""
    out = {}
    for i in range(0, len(codes), PACK):
        part = codes[i:i+PACK]
        rows = get('preview/C/M/HS', {'reporterCode': REPORTERS[place], 'period': month.replace('-', ''), 'cmdCode': ','.join(part), 'flowCode': ','.join(FLOWS),
                                      'partnerCode': 0, 'partner2Code': 0, 'customsCode': 'C00', 'motCode': 0})
        if len(rows) >= CAP:
            raise ValueError('Comtrade answer truncated')
        for row in rows:
            code, flow, value = row['cmdCode'], row['flowCode'], row['primaryValue']
            if row['reporterCode'] != REPORTERS[place] or str(row['period']) != month.replace('-', '') or row['partnerCode'] != 0 or code not in part or flow not in FLOWS:
                raise ValueError('Unexpected Comtrade row')
            if not isinstance(value, (int, float)) or value < 0 or flow in out.get(code, {}):
                raise ValueError('Invalid or duplicate Comtrade value')
            out.setdefault(code, {})[flow] = round(value)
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
            got = month_cells(place, month, codes, get)
            if not got:
                raise ValueError('Empty month '+month)
            have[place][month] = {'at': at, 'codes': codes, 'v': got}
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


def main():
    codes = sorted(set((ROOT/'codes.txt').read_text().split()))
    have = load()
    left, bad = refresh(have, codes, int(sys.argv[1]) if len(sys.argv) > 1 else 900)
    save(have)
    STATE.write_text(json.dumps({'ok': not bad, 'left': left, 'checkedAt': dt.datetime.now(dt.timezone.utc).isoformat(),
                                 'latest': {p: max(m) for p, m in have.items() if m}, **({'error': bad} if bad else {})}, ensure_ascii=False)+'\n')
    if len(bad) == len(REPORTERS):
        sys.exit('모든 나라 실패')


if __name__ == '__main__':
    main()
