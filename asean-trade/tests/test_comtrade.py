import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import comtrade as c


def row(code, flow='X', value=5, **more):
    return {'reporterCode': 458, 'period': '202601', 'partnerCode': 0, 'cmdCode': code, 'flowCode': flow, 'primaryValue': value, **more}


class Comtrade(unittest.TestCase):
    def test_month(self):
        self.assertEqual(c.month_cells('MY', '2026-01', ['9102', '8415'], lambda p, q: [row('9102'), row('9102', 'M', 2.4)]), {'9102': {'X': 5, 'M': 2}})

    def test_bad_answers(self):
        for rows in ([row('9102')]*2, [row('9102')]*500, [row('9102', value=None)], [row('1111')], [row('9102', period='202512')], [row('9102', partnerCode=842)], [row('9102', reporterCode=764)]):
            with self.assertRaises(ValueError):
                c.month_cells('MY', '2026-01', ['9102'], lambda p, q, r=rows: r)

    def test_only_changed_months(self):
        asked = []

        def get(path, q):
            if path.startswith('getDA'):
                return [{'reporterCode': q['reporterCode'], 'period': 202601, 'lastReleased': 'b'}, {'reporterCode': q['reporterCode'], 'period': 202512, 'lastReleased': 'a'}]
            asked.append((q['reporterCode'], q['period']))
            return [row('9102', reporterCode=q['reporterCode'], period=q['period'])]
        have = {p: {m: {'at': 'a', 'codes': ['9102'], 'v': {}} for m in ('2025-12', '2026-01')} for p in c.REPORTERS}
        self.assertEqual(c.refresh(have, ['9102'], 99, get, lambda *a: None), (0, {}))
        self.assertEqual({p for _, p in asked}, {'202601'})
        self.assertEqual(have['MY']['2026-01']['v'], {'9102': {'X': 5}})

    def test_failure_keeps_old(self):
        def get(path, q):
            if path.startswith('getDA'):
                return [{'reporterCode': q['reporterCode'], 'period': 202601, 'lastReleased': 'b'}]
            raise ValueError('x')
        old = {'at': 'a', 'codes': ['9102'], 'v': {'9102': {'X': 1}}}
        have = {'MY': {'2026-01': old}}
        left, bad = c.refresh(have, ['9102'], 99, get, lambda *a: None)
        self.assertEqual((have['MY']['2026-01'], left, len(bad)), (old, 4, 4))

    def test_series(self):
        have = {'MY': {'2024-12': {'v': {'a': {'X': 10, 'RX': 2}}}, '2025-01': {'v': {'a': {'X': 10, 'RX': 2, 'M': 7}}}, '2025-02': {'v': {}}},
                'TH': {'2025-01': {'v': {'a': {'X': 3, 'RX': 1}}}}}
        self.assertEqual(c.series({'places': ['MY'], 'codes': ['a'], 'flow': 'export'}, have), {'2024-12': 10, '2025-01': 8})
        self.assertEqual(c.series({'places': ['MY'], 'codes': ['a'], 'flow': 'import'}, have), {'2025-01': 7})
        self.assertEqual(c.series({'places': ['MY', 'TH'], 'codes': ['a'], 'flow': 'export'}, have), {'2025-01': 11})

    def test_origins(self):
        seen = []

        def get(path, q):
            seen.append((q['cmdCode'], q['partnerCode'], q['flowCode']))
            return [row('3304', 'M', 7, partnerCode=410), row('3304', 'M', 3, partnerCode=392)] if q['partnerCode'] != '0' else [row('9102')]
        got = c.month_cells('MY', '2026-01', ['9102', '3304@'], get)
        self.assertEqual(got, {'9102': {'X': 5}, '3304@KR': {'M': 7}, '3304@JP': {'M': 3}})
        self.assertEqual(seen, [('9102', '0', 'X,M,RX'), ('3304', '410,392,156,251,842', 'M')])
        self.assertEqual(c.series({'places': ['MY'], 'codes': ['3304'], 'flow': 'import', 'origin': 'KR'}, {'MY': {'2026-01': {'v': got}}}), {'2026-01': 7})
        with self.assertRaises(ValueError):
            c.month_cells('MY', '2026-01', ['3304@'], lambda p, q: [row('3304', 'M', 7, partnerCode=36)])

    def test_new_codes_only(self):
        def get(path, q):
            if path.startswith('getDA'):
                return [{'reporterCode': q['reporterCode'], 'period': 202601, 'lastReleased': 'a'}]
            self.assertEqual(q['cmdCode'], '8415')
            return [row('8415', reporterCode=q['reporterCode'])]
        have = {p: {'2026-01': {'at': 'a', 'codes': ['9102'], 'v': {'9102': {'X': 1}}}} for p in c.REPORTERS}
        c.refresh(have, ['8415', '9102'], 99, get, lambda *a: None)
        self.assertEqual(have['MY']['2026-01']['v'], {'9102': {'X': 1}, '8415': {'X': 5}})


if __name__ == '__main__':
    unittest.main()
