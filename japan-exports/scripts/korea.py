"""한국 회사별 수출 — 관세청 수출입무역통계(tradedata.go.kr)의 시군구 × 품목. 표준 라이브러리만.

공장·본사가 수출을 신고하는 곳이 한 회사로 좁혀지는 칸만 쓴다. 읽는 법은 수출사무라이(Export-Samurai/update.py)와 같다.
시군구 번호는 관세청 고유 번호라 짐작이 틀릴 수 있다 → check(2025-12~2026-11 합, 천 달러)와 3% 안에서 맞는 번호만 쓰고, 하나도 안 맞으면 그 회사를 싣지 않는다.
data/korea.json {"checkedAt","picked":{칸:번호},"cells":{칸:{달:천 달러}}}   주인은 japan-exports.yml
"""
import datetime as dt
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]/'data'/'korea.json'
URL = 'https://tradedata.go.kr/cts/hmpg/retrieveTradeRegion.do'
FIRST, SECS, SINCE, UNTIL = 2020, 240, '2025-12', '2026-11'
SEOUL = [str(n) for n in range(100, 159) if n != 138]          # 송파구 번호를 몰라 서울 번호를 차례로 대 본다 — 확인값과 맞는 것만 쓴다
# 품목 id: [(시도, 시군구 번호 후보, HS6, 확인값)]
CELLS = {
    'kx003230': [('48', ('627',), '190230', 614553), ('51', ('220',), '190230', 504287), ('52', ('570',), '190230', 121338)],
    'kx004370': [('26', ('617',), '190230', 234148), ('47', ('730',), '190230', 52471)],
    'kx007310': [('41', ('450', '459'), '190230', 103946)],
    'kx278470': [('11', ('138', '710', *SEOUL), '330499', 915646)],
    'kx192820': [('41', ('445',), '330499', 298405)],
    'kx161890': [('36', ('339', '110'), '330499', 101186)],
    'kx241710': [('43', ('369',), '330499', 102222)],
    'kx145020': [('51', ('200',), '300249', 146425), ('51', ('200',), '330499', 101778)],
    'kx069620': [('41', ('445',), '300249', 195077)],
    'kx086900': [('43', ('360', '361'), '300249', 61567)],
    'kx041830': [('11', ('135',), '901819', 78950)],
    'kx214150': [('11', ('135',), '901890', 205673)],
    'kx214450': [('51', ('210',), '330499', 137464)],
    'kx099190': [('11', ('137',), '382219', 81804), ('11', ('137',), '902789', 29546)],
    'kx280360': [('11', ('150',), '190590', 84963)],
    'kx000080': [('48', ('641', '630'), '220890', 48253)],
    'kx251970': [('28', ('403',), '392350', 14195), ('28', ('403',), '392330', 14056)],
}


def fetch(sido, sigungu, hs, first, last):
    """한 칸의 {달: 천 달러}."""
    data = urllib.parse.urlencode({
        'priodKind': 'MON', 'priodFr': first, 'priodTo': last, 'statsBase': 'acptDd', 'showPagingLine': '5000', 'sortColumn': '', 'sortOrder': '',
        'tradeKind': 'ETS_MNK_1040000A', 'sidosggKind': 'sgg', 'sidoCd': sido, 'sggCd': sigungu, 'imexTpcd': 'EXP_TMPR_CD',
        'hsSgnGrpCol': 'HS6_SGN', 'hsSgnWhrCol': 'HS6_SGN', 'hsSgn': hs}).encode()
    request = urllib.request.Request(URL, data=data, headers={
        'User-Agent': 'Mozilla/5.0 (compatible; EarningSamurai)', 'X-Requested-With': 'XMLHttpRequest',
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'Referer': 'https://tradedata.go.kr/cts/index.do'})
    with urllib.request.urlopen(request, timeout=45) as r:
        return parse(json.loads(r.read().decode('utf-8')))


def parse(doc):
    if 'items' not in doc or doc.get('searchresult', 'OK') != 'OK':
        raise ValueError(f'응답 이상: {list(doc)[:5]}')
    out = {}
    for row in doc['items']:
        month = str(row.get('priodTitle') or '').strip()
        if re.fullmatch(r'\d{4}\.\d{2}', month):
            out[month.replace('.', '-')] = round(float(str(row.get('expUsdAmt') or 0).replace(',', '')))
    return out


def matches(months, want):
    """확인 기간 열두 달의 합이 알려진 값과 3% 안에서 맞는지."""
    return abs(sum(v for m, v in months.items() if SINCE <= m <= UNTIL)/want-1) <= .03


def items(db):
    """{품목 id: {달: 달러}} — 칸이 모두 확인된 회사만. 어느 칸이든 자료가 나온 마지막 달까지, 신고가 없던 달은 0."""
    cells, out = db.get('cells') or {}, {}
    last = max((m for v in cells.values() for m in v), default='')
    for key, parts in CELLS.items():
        tables = [cells.get(f'{sido}|{hs}|{key}') for sido, _, hs, _ in parts]
        if not all(tables):
            continue
        months = [f'{y}-{m:02d}' for y in range(FIRST, int(last[:4])+1) for m in range(1, 13) if f'{y}-{m:02d}' <= last]
        out[key] = {m: sum(t.get(m, 0) for t in tables)*1000 for m in months}
        while out[key] and not next(iter(out[key].values())):      # 신고가 시작되기 전
            del out[key][next(iter(out[key]))]
    return out


def mark(row):
    """대 본 번호까지 적어 둔다 — 후보를 고치면 여섯 시간을 기다리지 않고 다시 받는다."""
    return f'{row[0]}|{len(row[2])}:{row[2][0]}'


def collect(now=None, get=fetch, say=print, secs=SECS):
    """새 달이 나올 때까지는 여섯 시간마다, 나온 뒤에는 한 주에 한 번. 시간이 모자라 못 받은 칸은 다음 실행이 바로 잇는다."""
    now = now or dt.datetime.now(dt.timezone.utc)
    db = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    cells, picked = db.setdefault('cells', {}), db.setdefault('picked', {})
    closed = f'{(now.replace(day=1)-dt.timedelta(1)):%Y-%m}'
    names = [(f'{sido}|{hs}|{key}', sido, codes, hs, want) for key, parts in CELLS.items() for sido, codes, hs, want in parts]
    full = all(n[0] in cells for n in names) and max((m for v in cells.values() for m in v), default='') >= closed
    missing = [n for n in names if n[0] not in cells]
    tried = set(db.get('tried', []))             # 새로 적은 칸은 여섯 시간을 기다리지 않고 바로 받는다
    more = bool(db.get('checkedAt') and missing and (db.get('more', True) or any(mark(n) not in tried for n in missing)))
    if db.get('checkedAt') and not more and now-dt.datetime.fromisoformat(db['checkedAt']) < (dt.timedelta(days=6) if full else dt.timedelta(hours=6)):
        return
    todo = missing if more else missing+[n for n in names if n[0] in cells]
    start, failed, cut = time.time(), 0, False
    for name, sido, codes, hs, want in todo:
        cut = time.time()-start > secs
        if cut or failed >= 3:
            break
        try:
            if name not in picked:
                sums = []
                for code in codes:
                    months = get(sido, code, hs, SINCE.replace('-', ''), UNTIL.replace('-', ''))
                    sums.append(f'{code}={sum(months.values())}')
                    if matches(months, want):
                        picked[name] = code
                        break
                    time.sleep(.4)
                else:
                    say(f'  ! {name} 확인값과 맞는 시군구 번호가 없음 (확인값 {want}): '+' '.join(sums))
                    tried.add(mark((name, sido, codes)))
                    continue
            old, table = cells.get(name) or {}, {}
            for year in range(now.year-1 if old else FIRST, now.year+1):
                table.update(get(sido, picked[name], hs, f'{year}01', min(f'{year}12', closed.replace('-', ''))))
                time.sleep(.4)
            cells[name] = {**old, **table}
            tried.add(mark((name, sido, codes)))
            failed = 0
        except Exception as error:               # noqa: BLE001 — 앞의 값이 남는다
            failed += 1
            say(f'  ! {name} {error!r}'[:140])
    db['more'] = cut and any(n[0] not in cells for n in names)
    db['tried'] = sorted(tried)
    db['checkedAt'] = now.isoformat(timespec='seconds')
    db['cells'] = {k: dict(sorted(v.items())) for k, v in sorted(cells.items())}
    OUT.write_text(json.dumps(db, separators=(',', ':'))+'\n', encoding='utf-8')
    say(f'한국 수출: 칸 {len(cells)}/{len(names)} · 회사 {len(items(db))}/{len(CELLS)}')


if __name__ == '__main__':
    collect()
