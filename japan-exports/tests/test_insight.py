import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import insight

WAVE = [100, 110, 90, 130, 150, 120, 80, 100, 140, 160, 130, 90, 70, 120, 170, 200, 180, 150, 130, 160, 210, 260, 240, 200]


def months(wave=WAVE):
    return {f'{2021+i//4}-{i%4*3+m:02d}': v for i, v in enumerate(wave) for m in (1, 2, 3)}


def page(wave=WAVE, **more):
    points = [[f'{i%4+1}Q{21+i//4}', v*3] for i, v in enumerate(wave)]
    return {'fin': {'jp:1': {'points': points}}, 'seg': {}, 'geo': {}, **more}


PAIR = {'id': 'a', 'name': '품목', 'co': '회사', 'key': 'jp:1', 'sales': '전체', 'lag': 0}


class Insight(unittest.TestCase):
    def test_moves_together(self):
        row, _ = insight.measure(PAIR, months(), '2026-12', page())
        self.assertEqual((row['r'], row['n'], row['now'][0]), (1.0, 20, '4Q26'))
        self.assertEqual(row['y3'], 25)
        self.assertEqual(row['item'], row['comp'])

    def test_unfinished_quarter_is_not_a_quarter(self):
        part = {k: v for k, v in months().items() if k <= '2026-11'}
        row, _ = insight.measure(PAIR, part, '2026-11', page())
        self.assertNotIn('4Q26', row['item'])
        self.assertEqual(row['now'], ["4Q26", 25])

    def test_flat_or_opposite_sales_are_dropped(self):
        flat = [100+i*.5 for i in range(24)]
        for wave in (flat, [300-v for v in WAVE]):
            self.assertIn('기준 미달', insight.measure(PAIR, months(), '2026-12', page(wave))[1])

    def test_stopped_or_missing_sales_are_named(self):
        self.assertEqual(insight.measure(PAIR, months(), '2026-12', page(WAVE[:18]))[1], '매출이 멈춤')
        self.assertEqual(insight.measure({**PAIR, 'sales': '없는 사업'}, months(), '2026-12', page())[1], '매출 없음')
        self.assertEqual(insight.measure(PAIR, None, '', page())[1], '품목 없음')

    def test_segment_and_region_columns(self):
        block = {'names': ['가', '나'], 'pts': [['1Q24', 1, 2], ['2Q24', 3, None]]}
        p = page(seg={'jp:1': block}, geo={'jp:1': block})
        self.assertEqual(insight.sales_of(p, 'jp:1', '나'), {2024*4: 2})
        self.assertEqual(insight.sales_of(p, 'jp:1', '지역:가'), {2024*4: 1, 2024*4+1: 3})

    def test_lost_sources_never_overwrite(self):
        with self.assertRaises(ValueError):
            insight.build({'jp': [PAIR, {**PAIR, 'id': 'b'}]}, {'jp': {'a': months()}}, page(), say=lambda *_: None)

    def test_pairs_file(self):
        pairs = json.loads(insight.PAIRS.read_text(encoding='utf-8'))
        self.assertEqual(set(pairs), {'jp', 'ex', 'im'})
        for rows in pairs.values():
            self.assertEqual(len({r['id'] for r in rows}), len(rows))
            for r in rows:
                self.assertEqual(set(r), {'id', 'name', 'co', 'key', 'sales', 'lag'})
        self.assertIn('340540', insight.codes('jp'))
        self.assertIn('11110', insight.codes('ex'))


if __name__ == '__main__':
    unittest.main()
