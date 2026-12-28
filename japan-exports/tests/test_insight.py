import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import insight
import prices

WAVE = [100, 110, 90, 130, 150, 120, 80, 100, 140, 160, 130, 90, 70, 120, 170, 200, 180, 150, 130, 160, 210, 260, 240, 200]


def months(wave=WAVE):
    return {f'{2021+i//4}-{i%4*3+m:02d}': v for i, v in enumerate(wave) for m in (1, 2, 3)}


def page(wave=WAVE, **more):
    points = [[f'{i%4+1}Q{21+i//4}', v*3] for i, v in enumerate(wave)]
    return {'fin': {'jp:1': {'points': points}}, 'seg': {}, 'geo': {}, **more}


CO = {'co': '회사', 'key': 'jp:1', 'sales': '전체', 'lag': 0}
ROW = {'id': 'a', 'name': '품목', 'cos': [CO]}
QUIET = dict(say=lambda *_: None)


def weeks(n=30):
    day = insight.dt.date(2026, 5, 3)
    return {'jp:1': [(day+insight.dt.timedelta(7*i), 100+i) for i in range(n)]}


class Insight(unittest.TestCase):
    def test_moves_together(self):
        row, lost = insight.measure(ROW, months(), page(), **QUIET)
        co = row['cos'][0]
        self.assertEqual((co['r'], co['n'], co['same'], row['now'][0], lost), (1.0, 20, 20, '4Q26', 0))
        self.assertEqual((row['y3'], row['was'], row['v'][-1], row['g'][-1], len(row['v'])), (25, 85, 200, 25, 60))
        self.assertEqual(row['item'], co['comp'])

    def test_unfinished_quarter_is_not_a_quarter(self):
        part = {k: v for k, v in months().items() if k <= '2026-11'}
        row, _ = insight.measure(ROW, part, page(), **QUIET)
        self.assertNotIn('4Q26', row['item'])
        self.assertEqual(row['now'], ['4Q26', 25])

    def test_weak_companies_stay_but_an_item_needs_a_strong_one(self):
        both = page()
        both['fin']['jp:2'] = page([300-v for v in WAVE])['fin']['jp:1']
        weak = {**CO, 'co': '반대', 'key': 'jp:2'}
        row, _ = insight.measure({**ROW, 'cos': [weak, CO]}, months(), both, **QUIET)
        self.assertEqual([c['co'] for c in row['cos']], ['회사', '반대'])
        self.assertLess(row['cos'][1]['r'], 0)
        self.assertEqual(insight.measure({**ROW, 'cos': [weak]}, months(), both, **QUIET), (None, 0))

    def test_stopped_or_missing_sales_are_named(self):
        item, quarter = insight.yoy(insight.quarters(months())), 2026*4+3
        self.assertEqual(insight.company(CO, item, quarter, page(WAVE[:18]))[1], '매출이 멈춤')
        self.assertEqual(insight.company({**CO, 'sales': '없는 사업'}, item, quarter, page())[1], '매출 없음')
        self.assertEqual(insight.measure(ROW, None, page(), **QUIET), (None, 1))

    def test_signal(self):
        for args, want in (((20, 48, 60, 13), '둔화'), ((4, 19, 37, -9), '둔화'), ((14, 21, 21, 6), '둔화'), ((-1, 4, 65, -7), '부진'),
                           ((-15, -34, 80, 4), '회복'), ((94, 65, 101, 25), '가속'), ((119, 121, 132, 118), '강세'), ((13, 15, 22, 2), '보합')):
            self.assertEqual(insight.signal(*args), want, args)

    def test_prices_by_month(self):
        first, values, r3 = insight.monthly(weeks()['jp:1'])
        self.assertEqual((first, len(values), values[-1]), ('2026-05', 7, 129))
        self.assertEqual(r3, round((129/116-1)*100))

    def test_long_prices_give_two_more_correlations(self):
        long = {'jp:1': ['2021-01', [v for v in WAVE for _ in range(3)]]}
        out = insight.build({'jp': [ROW]}, {'jp': {'a': months()}}, page(), {}, long=long, **QUIET)
        co = out['jp'][0]['cos'][0]
        self.assertEqual((co['pi'], co['ps'], 'of' in co), (1, 1, False))
        self.assertEqual(out['amt']['jp:1'][''][0], '1Q21')
        self.assertNotIn('pi', insight.build({'jp': [ROW]}, {'jp': {'a': months()}}, page(), weeks(), **QUIET)['jp'][0]['cos'][0])

    def test_route(self):
        catalog = {'x': {'partner': 'ID+JP+CN'}, 'y': {'places': ['TH']}, 'z': {'reporters': ['FR'], 'partner': 'WORLD'}}
        for market, row, want in (('ei', {'id': 'x', 'name': '아시아산 피아노'}, ['인도네시아·일본·중국', '유럽', '피아노']),
                                  ('sx', {'id': 'y', 'name': '태국 베어링'}, ['태국', '전 세계', '베어링']),
                                  ('ee', {'id': 'z', 'name': '프랑스 샴페인'}, ['프랑스', '전 세계', '샴페인']),
                                  ('jp', {'id': '1', 'name': '게임기'}, ['일본', '전 세계', '게임기'])):
            self.assertEqual(insight.route(row, market, catalog), want)
        for path, markets in (('eu-trade', ('ee', 'ei')), ('japan-imports', ('ji',)), ('asean-trade', ('sx', 'si'))):
            table = {i['id']: i for i in json.loads((insight.REPO/path/'catalog.json').read_text(encoding='utf-8'))}
            for market in markets:
                for row in json.loads(insight.PAIRS.read_text(encoding='utf-8'))[market]:
                    self.assertTrue(all(insight.route(row, market, table)))

    def test_monthly_closes(self):
        chart = {'meta': {'currency': 'JPY', 'gmtoffset': 32400}, 'timestamp': [1609426800, 1612105200, 1612500000],
                 'indicators': {'quote': [{'close': [10, 20, 21]}]}}
        self.assertEqual(prices.closes(chart, 'JPY'), ['2021-01', [10, 21]])
        self.assertIsNone(prices.closes(chart, 'USD'))
        keys = {c['key'] for rows in json.loads(insight.PAIRS.read_text(encoding='utf-8')).values() for r in rows for c in r['cos']}
        self.assertEqual([k for k in keys if not prices.symbol(k)], [])

    def test_segment_and_region_columns(self):
        block = {'names': ['가', '나'], 'pts': [['1Q24', 1, 2], ['2Q24', 3, None]]}
        p = page(seg={'jp:1': block}, geo={'jp:1': block})
        self.assertEqual(insight.sales_of(p, 'jp:1', '나'), {2024*4: 2})
        self.assertEqual(insight.sales_of(p, 'jp:1', '지역:가'), {2024*4: 1, 2024*4+1: 3})

    def test_segment_is_compared_with_the_whole_company_on_the_same_quarters(self):
        half = {'names': ['시계'], 'pts': [[f'{i%4+1}Q{21+i//4}', v] for i, v in enumerate(WAVE)][6:]}
        whole = page([300-v for v in WAVE])
        whole['seg']['jp:1'] = half
        co, _ = insight.company({**CO, 'sales': '시계'}, insight.yoy(insight.quarters(months())), 2026*4+3, whole)
        self.assertEqual((co['r'], co['n'], co['sales']), (1.0, 14, '시계'))
        self.assertEqual([(b['sales'], b['r'] < 0, b['n']) for b in co['by']], [('', True, 14)])
        self.assertNotIn('by', insight.company(CO, insight.yoy(insight.quarters(months())), 2026*4+3, page())[0])

    def test_region_where_the_goods_are_sold(self):
        flat, item, quarter = [300-v for v in WAVE], insight.yoy(insight.quarters(months())), 2026*4+3
        block = {'names': ['일본', '미국', '유럽'], 'pts': [[f'{i%4+1}Q{21+i//4}', 300, v, v] for i, v in enumerate(WAVE)]}
        p = page(flat, geo={'jp:1': block})
        self.assertEqual([insight.region_of(p, 'jp:1', m) for m in ('im', 'ei', 'jp', 'ji', 'si')], ['지역:미국', '지역:유럽', '지역:해외 합계', '지역:일본', None])
        co, _ = insight.company(CO, item, quarter, p, 'jp')
        self.assertEqual((co['sales'], co['r'], [(b['sales'], b['r'] < 0) for b in co['by']]), ('해외', 1.0, [('', True)]))   # 전사가 안 맞고 지역이 맞으면 지역으로
        self.assertEqual(insight.company({**CO, 'sales': '지역:해외 합계'}, item, quarter, p)[0]['sales'], '해외')
        # 본국이 두 줄로 나뉘면 해외 합계를 어림하지 않는다
        block['names'][1] = '일본(기타)'
        self.assertIsNone(insight.region_of(p, 'jp:1', 'jp'))

    def test_lower_of_the_whole_period_and_since_2023(self):
        item = {2022*4+i: v for i, v in enumerate([.9, .8, .9, .7]+[.1, -.1]*7)}
        rebound = {t: (v if t < insight.AFTER else -v) for t, v in item.items()}
        self.assertGreater(insight.fit(item, rebound, 0)[0], .6)
        self.assertEqual(round(insight.steady(item, rebound, 0)[0], 6), -1)

    def test_finer_items_follow_their_parent(self):
        kin = {**ROW, 'id': 'b', 'kin': 'a', 'cos': [CO]}
        rows = insight.build({'jp': [ROW, kin]}, {'jp': {'a': months(), 'b': months()}}, page(), weeks(), **QUIET)['jp']
        self.assertEqual([r.get('kin') for r in rows], [None, 'a'])
        flat = months([300-v for v in WAVE])
        rows = insight.build({'jp': [ROW, kin]}, {'jp': {'a': flat, 'b': months()}}, page(), weeks(), **QUIET)['jp']
        self.assertEqual([(r['id'], r.get('kin')) for r in rows], [('b', None)])

    def test_lost_sources_never_overwrite(self):
        with self.assertRaises(ValueError):
            insight.build({'jp': [ROW, {**ROW, 'id': 'b'}]}, {'jp': {'a': months()}}, page(), weeks(), **QUIET)
        with self.assertRaises(ValueError):
            insight.build({'jp': [ROW]}, {'jp': {'a': months()}}, page(), {}, **QUIET)
        self.assertIn('jp:1', insight.build({'jp': [ROW]}, {'jp': {'a': months()}}, page(), weeks(), **QUIET)['px'])

    def test_pairs_file(self):
        pairs = json.loads(insight.PAIRS.read_text(encoding='utf-8'))
        self.assertEqual(set(pairs), {'jp', 'ji', 'ex', 'im', 'ee', 'ei', 'sx', 'si', 'kx'})
        for rows in pairs.values():
            self.assertEqual(len({r['id'] for r in rows}), len(rows))
            for r in rows:
                self.assertEqual(set(r)-{'kin', 'codes', 'keep', 'raw', 'cost', 'own'}, {'id', 'name', 'cos'})
                self.assertIn(r.get('kin', r['id']), {x['id'] for x in rows if 'kin' not in x})
                self.assertEqual(len({c['key'] for c in r['cos']}), len(r['cos']))
                for c in r['cos']:
                    self.assertEqual(set(c)-{'main'}, {'co', 'key', 'sales', 'lag'})
        self.assertIn('340540', insight.codes('jp'))
        self.assertIn('11110', insight.codes('ex'))
        europe = {i['id']: i['flow'] for i in json.loads((insight.REPO/'eu-trade/catalog.json').read_text(encoding='utf-8'))}
        for market, flow in (('ee', 'export'), ('ei', 'import')):
            self.assertEqual({europe.get(r['id']) for r in pairs[market]}, {flow})
        asean = {i['id']: i['flow'] for i in json.loads((insight.REPO/'asean-trade/catalog.json').read_text(encoding='utf-8'))}
        for market, flow in (('sx', 'export'), ('si', 'import')):
            self.assertEqual({asean.get(r['id']) for r in pairs[market]}, {flow})
        self.assertLessEqual({r['id'] for r in pairs['ji']}, {i['id'] for i in json.loads((insight.REPO/'japan-imports/catalog.json').read_text(encoding='utf-8'))})

    def test_a_segment_bigger_than_the_company_is_not_a_base(self):
        # 에이피알 「화장품부문」은 계열사끼리 거래까지 더해 전사보다 크다(3Q26 1.0조 대 0.77조) — 전사로만 잰다
        pairs = json.loads(insight.PAIRS.read_text(encoding='utf-8'))
        self.assertEqual({c['sales'] for rows in pairs.values() for r in rows for c in r['cos'] if c['key'] == 'kr:278470'}, {'전체'})

    def test_domestic_goods_use_only_the_home_entity(self):
        geo = {'names': ['국내', '해외'], 'pts': [[f'{i%4+1}Q{21+i//4}', v, 300-v] for i, v in enumerate(WAVE)]}
        item = insight.yoy(insight.quarters(months()))
        for name, want in (('지역:국내', (1.0, '국내', False)), ('지역:해외', (True, None, True))):
            p = page([300-v for v in WAVE])
            p['fin']['kr:1'], p['geo'] = p['fin']['jp:1'], {'kr:1': geo}
            co, _ = insight.company({'co': '가', 'key': 'kr:1', 'sales': name, 'lag': 0}, item, 2026*4+3, p, 'ei')
            if want[1]:
                self.assertEqual((co['r'], co['sales'], 'by' in co), want)

    def test_every_company_has_a_sector(self):
        sectors = json.loads(insight.SECTORS.read_text(encoding='utf-8'))
        every = [k for keys in sectors.values() for k in keys]
        self.assertEqual(len(every), len(set(every)))
        keys = {c['key'] for rows in json.loads(insight.PAIRS.read_text(encoding='utf-8')).values() for r in rows for c in r['cos']}
        self.assertEqual(keys-set(every), set())

    def test_one_weak_sign_keeps_a_company_out_of_the_strong_group(self):
        def out(y=(30, 20), sig='강세', comp=12, op=(1, 1, 1, 1, 2), to=(), r=.8, **more):
            rows = [dict(id=str(i), name=str(i), month='2026-11', y3=v, was=10, sig=sig if i == 0 else '강세', v=[i], to=list(to) if i == 0 else [],
                         cos=[dict(co='가', key='jp:1', r=r, comp={'3Q26': comp})], **(more if i == 0 else {})) for i, v in enumerate(y)]
            return insight.verdicts({'jp': rows, 'amt': {'jp:1': {'op': ['1Q25', list(op)]}}}, {'소비재': ['jp:1']})
        state = lambda **k: out(**k)[0]['state']
        self.assertEqual((state(), out()[0]['sec'], out()[0]['op']), (3, '소비재', 100))
        for change in (dict(y=(30, -5)), dict(y=(30, 4)), dict(sig='둔화'), dict(comp=-1), dict(comp=3), dict(op=(3, 1, 1, 1, 2)), dict(to=[['미국', -3, 5, 40]])):
            self.assertEqual(state(**change), 1, change)
        self.assertEqual(state(y=(-9, -5), sig='부진'), 0)
        # 매출과 상관이 낮으면 모두 강해도 갈래에서 뺀다(코스메카코리아·롯데웰푸드)
        self.assertEqual((state(r=.18, own=1, y=(30,)), state(r=.4, own=1, y=(30,))), (-1, 3))
        self.assertEqual(len(out(cost=1)[0]['ev']), 1)

    def test_turns_need_a_clear_and_steady_change(self):
        def got(y=40, before=10, g=(38, 42), r=.8, done='3Q26', now='4Q26', own=1):
            row = dict(id='x', name='x', month='2026-11', own=own, item={done: before}, now=[now, y], g=[0]*58+list(g), v=[1]*60,
                       cos=[dict(co='가', key='jp:1', r=r, sales='', comp={done: 5})])
            return [(t['up'], t['was'], t['now']) for t in insight.turns({'jp': [row], 'co': [dict(key='jp:1', ev=[['jp', 'x', 1]])], 'amt': {}})]
        self.assertEqual(got(), [(1, ['3Q26', 10], ['4Q26', 40])])
        self.assertEqual(got(y=-5, before=20, g=(-3, -7)), [(0, ['3Q26', 20], ['4Q26', -5])])
        # 조금 바뀜 · 한 달만 튐 · 매출과 따로 감 · 이미 매출이 나온 분기 · 금액을 견줄 수 없음
        for change in (dict(y=15, g=(15, 15)), dict(g=(75, 5)), dict(r=.5), dict(done='4Q26'), dict(own=0)):
            self.assertEqual(got(**change), [], change)

    def test_the_main_business_comes_before_a_better_match(self):
        def row(i, r, **more):
            return dict(id=i, name=i, month='2026-11', y3=30, was=10, sig='강세', v=[r], to=[], own=1, cos=[dict(co='가', key='jp:1', r=r, comp={'3Q26': 12}, **more)])
        got = insight.verdicts({'jp': [row('기기', .8), row('화장품', .1, main=1)], 'amt': {}}, {'소비재': ['jp:1']})[0]
        self.assertEqual(([e[1] for e in got['ev']], got['state']), (['화장품', '기기'], 3))
        pairs = json.loads(insight.PAIRS.read_text(encoding='utf-8'))
        mains = [c['key'] for rows in pairs.values() for r in rows for c in r['cos'] if c.get('main')]
        self.assertEqual(len(mains), len(set(mains)))
        self.assertIn('kr:278470', mains)

    def test_a_quarter_ahead_is_marked_only_when_clearly_better(self):
        wave = [0, 30, 10, 60, -20, 45, 5, 70, -10, 35, 15, 55, -25, 40, 20, 65, -15, 50]
        start, item = 2022*4, {}
        item = {start+i: v/100 for i, v in enumerate(wave)}
        def page(shift):
            level, points = {t: 1000 for t in range(start-8, start)}, []
            for i in range(len(wave)):
                level[start+i] = level[start+i-4]*(1+(wave[i-shift] if i >= shift else 0)/100)
            return {'fin': {'jp:1': {'points': [[insight.label(t), v] for t, v in level.items()], 'cur': 'JPY'}}, 'seg': {}, 'geo': {}}
        pair = {'co': '가', 'key': 'jp:1', 'sales': '전체', 'lag': 0}
        same, _ = insight.company(pair, item, max(item), page(0))
        late, _ = insight.company(pair, item, max(item), page(1))
        self.assertEqual((same['lag'], same.get('lead'), late['lag'], late.get('lead')), (0, None, 1, 1))

    def test_size_against_the_matched_sales(self):
        row = {'month': '2026-10', 'v': [1000]*16}    # 천 엔 → 분기 300만 엔
        amt = {'cur': 'JPY', '': ['1Q25', [6]*7], '해외': ['1Q25', [3]*7]}
        rates = {'JPY': {f'{y}-{m:02d}': 150 for y in (2025, 2026) for m in (3, 6, 9, 12)}}
        self.assertAlmostEqual(insight.cover(row, 'jp', amt, '해외', rates), 1)
        self.assertIsNone(insight.cover(row, 'jp', amt, '해외', {}))
        self.assertEqual((insight.weight(amt, '해외'), insight.weight(amt, '')), (.5, 1))
        self.assertGreater(insight.rank({'r': .7}, .7), insight.rank({'r': .75}, 30))

    def test_split_codes_are_added_only_when_all_are_there(self):
        table = {'a': {'2026-01': 1, '2026-02': 2}, 'b': {'2026-02': 3}}
        self.assertEqual(insight.add(table, ['a', 'b']), {'2026-02': 5})
        self.assertIsNone(insight.add(table, ['a', 'c']))


if __name__ == '__main__':
    unittest.main()
