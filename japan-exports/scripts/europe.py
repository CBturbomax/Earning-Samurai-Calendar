"""유럽(EU) 월별 수출입 — Eurostat Comext 공식 API. 표준 라이브러리만.

값은 유로. 없는 달은 빈 칸으로 둔다(0 으로 채우지 않는다) — 나라마다 발표가 달라 최신 달은 몇 나라가 비어 있다.
"""
import gzip
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]/'data'
API = 'https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409'
START = '2020-01'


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


def survey(products, out=DATA/'eu-survey.json.gz', limit=540):
    """어떤 품목이 어느 회사 매출과 맞는지 찾기 위한 한 번짜리 넓은 훑기."""
    if out.exists():
        return
    six = SURVEY.split()
    cut = lambda codes, n: [codes[i:i+n] for i in range(0, len(codes), n)]
    jobs = [(COUNTRIES, ['WORLD'], c, 2) for c in cut(products+six, 25)]
    jobs += [(['EU27_2020'], ['EXT_EU27_2020'], c, 2) for c in cut(products+six, 100)]
    jobs += [(['EU27_2020'], ['EXT_EU27_2020', 'CN', 'KR', 'JP', 'TW', 'US', 'CH', 'VN'], c, 1) for c in cut(products+six, 40)]
    began, rows, bad = time.time(), {}, []

    def one(job):
        if time.time()-began > limit:
            return job, None
        try:
            return job, parse(fetch(address(*job)))
        except Exception as error:
            return job, error
    with ThreadPoolExecutor(3) as pool:
        for job, got in pool.map(one, jobs):
            if not isinstance(got, dict):
                bad.append((job[0][0], job[2][0], str(got)[:80]))
                continue
            for (r, p, c), values in got.items():
                if max(values.values()) >= 5e6:
                    rows[f'{job[3]}|{r}|{p}|{c}'] = {m: round(v/1e4) for m, v in values.items()}
    print('유럽 훑기', len(jobs), '묶음', len(rows), '줄', round(time.time()-began), '초', '실패', len(bad), bad[:5])
    if rows and len(bad) < len(jobs)/5:
        out.write_bytes(gzip.compress(json.dumps(rows, separators=(',', ':')).encode(), 9, mtime=0))


COUNTRIES = ['DE', 'NL', 'FR', 'IT', 'IE', 'DK', 'BE', 'ES', 'SE', 'FI', 'AT', 'HU', 'CZ', 'PL']
SURVEY = '''300220 300241 300212 300214 300215 300249 300290 300431 300432 300439 300490 300390 293712 293719 293399 293499
848610 848620 848640 848690 854231 854232 854233 854239 854121 854129 854110 854130 854140 854142 854143 854190
870321 870322 870323 870324 870331 870332 870333 870340 870350 870360 870370 870380 870421 870423 870120 870121 870431 870190 870194 870195
330300 330410 330420 330491 330499 330510 330590 330610 420221 420222 420231 420232 640399 640391 640351 640359 640291 640299 640411 640419 640340 640110
711311 711319 910111 910211 910212 910221 220410 220421 220820 220830 220850 220860 220870 220890 220300 220210 220299
841111 841112 841121 841122 841181 841182 841191 841199 880240 880220 880230 880330 880730 850231 841290 850760 850720 850710
901811 901812 901813 901814 901819 901820 901831 901832 901839 901841 901849 901850 901890 902110 902129 902131 902139 902140 902150 902190 901920
902212 902214 902230 902290 382200 382211 382212 382219 902780 902720 902750 902620 903149 903141 903180 903082
847130 847141 847149 847150 847160 847170 847180 847330 851712 851713 851761 851762 851770 851779 852990 852851 852859 852862 852869
950450 950300 950430 950420 950431 950691 950632 950639 950662 950670 871150 871140 871130 871120 871160 871200 871410
850440 850423 850422 850434 850431 850490 853710 853720 853590 853521 853529 850163 850164 850161 850152
841582 841581 841861 841869 841821 845011 842211 850811 851660 851671 843351 843359 843320 843280 842952 842951 842959 842720 842710 843049 843143 843149
401110 401120 401140 760120 760110 760612 760711 720851 721049 721012 720839 721070 730890 730820 730531
283691 282520 310210 310280 310240 310230 310420 310520 310530 310540 310559 380891 380892 380893 120991 381800 370790 370130
210690 190110 040690 180632 180690 090121 210111 240220 240411 240412 854340 190230 190590 160414 030214 020329 020230 100590 150910
961900 481810 900490 900410 900311 900150 900140 900130 900211 900219 852589 852580 852581 901380 900110 854470 854460 854442 854449
890392 890331 890332 890333 890120 890190 848180 848210 848340 841370 841350 841480 841490 842139 842199 392690 390110 390120 390210 390410 390330 390740 291736 290531
845710 845811 845630 846229 848071 851511 851580 842430 847989 847950 847982 845012 844332 844331 844399 853400 853690 853669 853890 903289 902610
470329 480256 481019 440710 441820 570330 940161 940360 940190 940320 940540 940542 940511 701990 700719 700721 681099 252329 690721 690723 691010 681511 681512 690919 282300 320611 320890 350691 340213 340130 340220 340250
271111 271121 270900 271012 271019 290511 292610 292690 293359 293339 300670 300510 300590 300650 300640 330749 330720 611020 610910 620342 620462 620140 620240 611030 621210'''
