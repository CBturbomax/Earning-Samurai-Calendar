"""Discover five-year highs across every Census five-digit End-use goods series."""
import argparse
import datetime as dt
import json
import math
import re
import urllib.request
from pathlib import Path
from collect import SOURCE, months_ending, month_key, same_data, xlsx_rows

ROOT = Path(__file__).resolve().parents[1]
# 한글 이름은 **영어 원이름**으로 찾는다. End-use 코드는 수입과 수출이 서로 다른 분류라,
# 코드로 찾으면 수입 11110(종이)이 수출 11110(연료유) 이름을 달았다(2026-12-24 에 고침).
KOREAN_NAMES = json.loads((ROOT/'enduse-ko.json').read_text(encoding='utf-8'))


# 신고가가 아니어도 늘 남겨 둘 품목 — 화면 맨 위 「주목 종목」이 쓴다(japan-exports/scripts/insight.py)
PAIRS = json.loads((ROOT.parent/'japan-exports/scripts/insight_pairs.json').read_text(encoding='utf-8'))
WATCHED = {(flow, pair['id'][2:]) for flow, key in (('export', 'ex'), ('import', 'im')) for pair in PAIRS[key]}


def korean_name(source_name):
    """'FRUITS,  FROZEN JUICES' 처럼 빈칸이 겹친 원이름도 같은 이름으로 본다. 모르는 이름은 원문 그대로."""
    return KOREAN_NAMES.get(' '.join(source_name.upper().split()), source_name)


def parse_discovery_rows(rows):
    rows = iter(rows)
    if next(rows, None) != ['DATE', 'ENDUSE', 'DESCRIPTION', 'VALUE']:
        raise ValueError('Unexpected Census schema')
    series = {}
    for date, code, description, value in rows:
        if not any((date, code, description, value)):
            continue
        if not re.fullmatch(r'\d{5}', code):
            continue
        month = month_key(date)
        item = series.setdefault(code, {'name': description, 'values': {}})
        if month in item['values']:
            raise ValueError('Duplicate category-month: '+code+' '+month)
        try:
            amount = float(value)
        except (ValueError, TypeError):
            amount = float('nan')
        item['values'][month] = amount
        item['name'] = description
    if not series:
        raise ValueError('No five-digit End-use series')
    return series

def build_from_rows(rows_by_flow):
    sources = {flow: parse_discovery_rows(rows_by_flow[flow]) for flow in ('import', 'export')}
    latest_by_flow = {flow: max(month for item in series.values() for month in item['values']) for flow, series in sources.items()}
    latest = min(latest_by_flow.values())
    months = months_ending(latest, 60)
    items, watch, coverage = [], [], {}
    for flow, series in sources.items():
        reasons = {'incomplete': 0, 'invalidValue': 0}
        eligible = 0
        for code, source in series.items():
            values = source['values']
            if any(month not in values for month in months):
                reasons['incomplete'] += 1
                continue
            ordered = [values[month] for month in months]
            if any(not math.isfinite(value) or value < 0 for value in ordered):
                reasons['invalidValue'] += 1
                continue
            eligible += 1
            averages = [sum(ordered[index:index+3])/3 for index in range(58)]
            peak = max(ordered)
            avg_peak = max(averages)
            if peak <= 0 or avg_peak <= 0:
                continue
            record = ordered[-1] >= peak
            ratio = averages[-1]/avg_peak
            if not record and ratio < .95:
                if (flow, code) in WATCHED:
                    watch.append({'flow':flow,'code':code,'values':dict(zip(months,ordered))})
                continue
            prior = sum(ordered[-15:-12])/3
            items.append({'id':f'us-{flow}-{code}', 'flow':flow, 'code':code,
                          'name':korean_name(source['name']),
                          'originalName':source['name'], 'sourceName':source['name'],
                          'values':{month:int(value) if value.is_integer() else value for month,value in zip(months,ordered)},
                          'record':record,'ratio':ratio*100,
                          'growth':(averages[-1]/prior-1)*100 if prior > 0 else None})
        coverage[flow] = {'totalItems':len(series),'eligibleItems':eligible,
                          'excludedItems':len(series)-eligible,'latestSourceMonth':latest_by_flow[flow],
                          'exclusionReasons':reasons}
    items.sort(key=lambda item:(not item['record'],-item['ratio'],-item['values'][latest],item['id']))
    return {'latestMonth':latest,'checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),
            'classification':'Census 5-digit End-use','unit':'USD','adjustment':'seasonally adjusted',
            'windowMonths':60,'sourceUrls':[SOURCE.format(flow) for flow in sources],
            'totalItems':sum(c['totalItems'] for c in coverage.values()),
            'eligibleItems':sum(c['eligibleItems'] for c in coverage.values()),
            'excludedItems':sum(c['excludedItems'] for c in coverage.values()),
            'counts':{flow:{key:value for key,value in c.items() if key.endswith('Items')} for flow,c in coverage.items()},
            'coverage':coverage,'items':items,'watch':watch}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source-dir',type=Path)
    args=parser.parse_args()
    status_path=ROOT/'data/discovery-status.json'
    try:
        rows={}
        for flow in ('import','export'):
            if args.source_dir:
                content=(args.source_dir/f'{flow}s_enduse.xlsx').read_bytes()
            else:
                request=urllib.request.Request(SOURCE.format(flow),headers={'User-Agent':'Mozilla/5.0 EarningSamurai public statistics tracker'})
                with urllib.request.urlopen(request,timeout=90) as response:
                    content=response.read()
            rows[flow]=xlsx_rows(content)
        data=build_from_rows(rows)
        path=ROOT/'data/discovery.json'
        old=json.loads(path.read_text()) if path.exists() else None
        if old and old['latestMonth'] > data['latestMonth']:
            raise ValueError('Source month moved backward')
        text=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n'
        # 확인 시각만 달라졌으면 파일을 다시 쓰지 않는다 — 15분마다 같은 자료가 커밋으로 쌓였다.
        # 확인 시각은 discovery-status.json 에 있다.
        if not old or not same_data(old,json.loads(text)):
            temp=path.with_suffix('.tmp')
            temp.write_text(text)
            temp.replace(path)
        status={'ok':True,'checkedAt':data['checkedAt'],'latestMonth':data['latestMonth']}
    except Exception as error:
        status={'ok':False,'checkedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'error':type(error).__name__}
        status_path.write_text(json.dumps(status)+'\n')
        raise
    status_path.write_text(json.dumps(status)+'\n')
    print(f"{len(data['items'])} hits / {data['eligibleItems']} eligible / {data['totalItems']} five-digit series; latest {data['latestMonth']}")

if __name__=='__main__': main()
