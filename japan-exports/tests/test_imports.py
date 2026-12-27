import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import imports

HEAD = 'Exp or Imp,Year,HS,{}Unit1,Unit2,'+','.join('Value-'+m for m in imports.MONTHS)
def table(rows, country=False, way='2'):
    return '\n'.join([HEAD.format('Country,' if country else '')]+[','.join([way, '2026', f"'{hs}'", *([place] if country else []), 'NO', '', *map(str, values), *['0']*(12-len(values))]) for hs, place, values in rows])


class ImportTests(unittest.TestCase):
    def test_codes_sum_by_place(self):
        text = table([('910212000', '105', [3, 4]), ('910212100', '105', [1, 1]), ('910212000', '111', [5, 0])], True)
        self.assertEqual(imports.parse(text, 2026, 2, {'910212'}, True), {('105', '910212'): [4, 5], ('111', '910212'): [5, 0]})

    def test_exports_and_wrong_years_are_refused(self):
        with self.assertRaises(ValueError):
            imports.parse(table([('910212000', '', [1])], way='1'), 2026, 1, {'910212'}, False)
        with self.assertRaises(ValueError):
            imports.parse(table([('910212000', '', [1])]), 2025, 1, {'910212'}, False)
        with self.assertRaises(ValueError):
            imports.parse(table([('910212000', '105', [1])], True), 2026, 1, {'910212'}, False)

    def test_half_filled_country_tables_are_not_shown(self):
        cells = {'WORLD|330499': [100, 100], '103|330499': [30, 30], '210|330499': [20, 20]}
        item = {'codes': ['330499'], 'partner': '103'}
        self.assertEqual(imports.series(item, {2026: (2, cells)}), {})
        self.assertEqual(imports.series(item, {2026: (2, {**cells, 'REST|330499': [50, 50]})}), {'2026-01': 30, '2026-02': 30})
        self.assertEqual(imports.series({'codes': ['330499'], 'partner': '103+210'}, {2026: (2, {**cells, 'REST|330499': [50, 50]})}), {'2026-01': 50, '2026-02': 50})

    def test_catalog_is_readable(self):
        rows = json.loads(imports.CATALOG.read_text(encoding='utf-8'))
        self.assertEqual(len({r['id'] for r in rows}), len(rows))
        for r in rows:
            self.assertRegex(r['partner'], r'^(WORLD|\d{3}(\+\d{3})*)$')
            self.assertTrue(r['codes'] and r['companies'])


if __name__ == '__main__':
    unittest.main()
