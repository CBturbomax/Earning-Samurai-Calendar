import sys
import unittest
from pathlib import Path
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


if __name__ == '__main__':
    unittest.main()
