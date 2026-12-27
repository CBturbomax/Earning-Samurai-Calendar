import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import europe


def stat(values, reporters=('DE', 'NL'), months=('2026-08', '2026-09')):
    axis = lambda keys: {'category': {'index': {k: i for i, k in enumerate(keys)}}}
    dims = dict(freq=['M'], reporter=reporters, partner=['WORLD'], product=['8486'], flow=['2'], indicators=['VALUE_IN_EUROS'], time=months)
    return {'id': list(dims), 'size': [len(v) for v in dims.values()], 'dimension': {k: axis(v) for k, v in dims.items()}, 'value': values}


class EuropeTests(unittest.TestCase):
    def test_cells_land_on_their_reporter_and_month(self):
        got = europe.parse(stat({'0': 5, '1': 6, '2': 7}))
        self.assertEqual(got, {('DE', 'WORLD', '8486'): {'2026-08': 5, '2026-09': 6}, ('NL', 'WORLD', '8486'): {'2026-08': 7}})

    def test_broken_answers_are_refused(self):
        for bad in (stat({'9': 1}), stat({'0': -1}), stat({'0': None}), {**stat({}), 'id': ['time']}):
            with self.assertRaises(ValueError):
                europe.parse(bad)

    def test_origins_can_be_added(self):
        rows = {('DE', 'CN', '9102'): {'2026-08': 3}, ('DE', 'TH', '9102'): {'2026-08': 4}}
        item = {'reporters': ['DE'], 'partner': 'CN+TH', 'codes': ['9102'], 'flow': 'import'}
        self.assertEqual(europe.series(item, rows, {}), {'2026-08': 7})

    def test_union_months_wait_for_the_large_countries(self):
        rows = {(r, 'WORLD', '8708'): {'2026-08': 1, **({} if r == 'DE' else {'2026-09': 1})} for r in europe.MEMBERS}
        self.assertEqual(europe.full_months(rows), {'2026-08'})
        full = {'import': {'2026-08'}, 'export': set()}
        item = {'flow': 'import', 'reporters': [europe.UNION], 'partner': 'CN', 'codes': ['1', '2']}
        cells = {(europe.UNION, 'CN', '1'): {'2026-08': 5, '2026-09': 6}, (europe.UNION, 'CN', '2'): {'2026-08': 7}}
        self.assertEqual(europe.series(item, cells, full), {'2026-08': 12})

    def test_a_month_needs_every_reporter_and_no_gap(self):
        item = {'flow': 'export', 'reporters': ['IT', 'FR'], 'partner': 'WORLD', 'codes': ['1']}
        cells = {('IT', 'WORLD', '1'): {'2026-05': 9, '2026-07': 1, '2026-08': 2, '2026-09': 3}, ('FR', 'WORLD', '1'): {'2026-05': 9, '2026-07': 10, '2026-08': 20}}
        self.assertEqual(europe.series(item, cells, {}), {'2026-07': 11, '2026-08': 22})

    def test_failure_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'eu.json').write_text('{"latestMonth":"2026-09","items":[]}')
            (root/'catalog.json').write_text('[]')
            with patch.object(europe, 'DATA', root), patch.object(europe, 'CATALOG', root/'catalog.json'), patch.object(europe, 'snapshot', side_effect=ValueError('x')):
                europe.collect()
            self.assertIn('2026-09', (root/'eu.json').read_text())
            self.assertFalse(json.loads((root/'eu-status.json').read_text())['ok'])


if __name__ == '__main__':
    unittest.main()
