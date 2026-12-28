import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import dest
import korea

NOW = dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc)


class Korea(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        for name, value in (('OUT', Path(self.dir.name)/'k.json'), ('CELLS', {'kx1': [('41', ('1', '2'), '330499', 1200)]})):
            p = patch.object(korea, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(korea.time, 'sleep')
        p.start()
        self.addCleanup(p.stop)

    def get(self, scale):
        def one(sido, code, hs, first, last):
            return {f'{y}-{m:02d}': 100*scale[code] for y in range(2020, 2027) for m in range(1, 13) if first <= f'{y}{m:02d}' <= last}
        return one

    def test_only_the_number_that_matches_the_known_total_is_used(self):
        korea.collect(NOW, self.get({'1': 5, '2': 1}), lambda *a: 0)
        db = json.loads(korea.OUT.read_text())
        self.assertEqual(db['picked'], {'41|330499|kx1': '2'})
        got = korea.items(db)['kx1']
        self.assertEqual((min(got), max(got), got['2026-11']), ('2020-01', '2026-11', 100000))

    def test_a_company_without_a_match_is_left_out(self):
        korea.collect(NOW, self.get({'1': 5, '2': 3}), lambda *a: 0)
        self.assertEqual(korea.items(json.loads(korea.OUT.read_text())), {})

    def test_known_numbers_are_kept_when_the_site_fails(self):
        korea.collect(NOW, self.get({'1': 1}), lambda *a: 0)
        before = json.loads(korea.OUT.read_text())['cells']

        def down(*a):
            raise OSError
        korea.collect(NOW+dt.timedelta(days=7), down, lambda *a: 0)
        self.assertEqual(json.loads(korea.OUT.read_text())['cells'], before)

    def test_a_new_company_does_not_wait_six_hours(self):
        one, two = ({f'kx{n}': [('41', ('1',), '330499', want)] for n, want in rows} for rows in (((1, 1200),), ((1, 1200), (2, 9))))
        with patch.object(korea, 'CELLS', one):
            korea.collect(NOW, self.get({'1': 1}), lambda *a: 0)
        asked = []
        with patch.object(korea, 'CELLS', two):
            for minutes in (30, 60):                           # 두 번째에는 이미 안 맞는 것으로 확인됐으니 다시 묻지 않는다
                korea.collect(NOW+dt.timedelta(minutes=minutes), lambda *a: asked.append(a) or self.get({'1': 1})(*a), lambda *a: 0)
        self.assertEqual(len(asked), 1)
        two['kx2'] = [('41', ('7', '8'), '330499', 2400)]         # 번호 후보를 고치면 바로 다시 받는다
        with patch.object(korea, 'CELLS', two):
            korea.collect(NOW+dt.timedelta(minutes=90), self.get({'1': 1, '7': 5, '8': 2}), lambda *a: 0)
        self.assertEqual(json.loads(korea.OUT.read_text())['picked']['41|330499|kx2'], '8')

    def test_cells_cut_off_by_time_are_taken_up_by_the_next_run(self):
        cells = {f'kx{n}': [('41', ('1',), '330499', 1200)] for n in (1, 2)}
        with patch.object(korea, 'CELLS', cells):
            clock = iter([0, 0, 999, 999, 999])
            with patch.object(korea.time, 'time', lambda: next(clock)):
                korea.collect(NOW, self.get({'1': 1}), lambda *a: 0, secs=10)
            self.assertEqual(list(korea.items(json.loads(korea.OUT.read_text()))), ['kx1'])
            asked = []

            def get(*a):
                asked.append(a)
                return self.get({'1': 1})(*a)
            korea.collect(NOW+dt.timedelta(minutes=30), get, lambda *a: 0)
            self.assertEqual(list(korea.items(json.loads(korea.OUT.read_text()))), ['kx1', 'kx2'])
            self.assertEqual(len(asked), 8)                    # 번호 확인 1 + 2020~2026
            korea.collect(NOW+dt.timedelta(minutes=60), get, lambda *a: 0)
            self.assertEqual(len(asked), 8)

    def test_error_answer(self):
        with self.assertRaises(ValueError):
            korea.parse({'searchresult': 'ERR'})
        self.assertEqual(korea.parse({'items': [{'priodTitle': '총계', 'expUsdAmt': '9'}, {'priodTitle': '2026.11', 'expUsdAmt': '1,234.0'}]}), {'2026-11': 1234})


class Destination(unittest.TestCase):
    HEAD = 'Exp or Imp,Year,HS,Country,Value-Jan,Value-Feb\n'

    def test_places(self):
        text = self.HEAD+"1,2026,'950450100',304,5,6\n1,2026,'950450200',601,1,1\n1,2026,'850000000',304,9,9\n"
        self.assertEqual(dest.parse(text, 2026, 2, {'games': ['950450']}), {'games': {'전체': [6, 7], '미국': [5, 6]}})
        with self.assertRaises(ValueError):
            dest.parse(text, 2025, 2, {'games': ['950450']})

    def test_every_pair_has_codes(self):
        self.assertTrue(all(c.isdigit() for codes in dest.wanted().values() for c in codes))
        self.assertEqual(len(dest.WHERE), sum(map(len, dest.PLACES.values())))
        self.assertLessEqual(set(dest.WHERE), set(dest.jp.COUNTRIES))


if __name__ == '__main__':
    unittest.main()
