"""보도자료 표 읽기(pr_table) — 칸 하나가 이상해도 표 전체를 버리지 않는다."""
import unittest

import pr_table as pt


class NumberCellTest(unittest.TestCase):
    def test_numbers(self):
        for cell, want in {"1,234": 1234, "$ 1,234.5": 1234.5, "(1,234)": -1234, "-5": -5, "0": 0, "12": 12}.items():
            self.assertEqual(want, pt.to_num(cell), cell)

    def test_not_numbers(self):
        for cell in ("—", "–", "-", "", ",", ",,", "(,)", "()", "$", "12%", "N/A", "1.2.3", "1.234,56", "Revenue"):
            self.assertIsNone(pt.to_num(cell), cell)

    def test_comma_cell_does_not_kill_the_table(self):
        """12/21~12/24: 쉼표만 든 칸 하나에 float('') 로 죽어 보도자료 사업부 수집이 사흘 동안 첫 회사에서 멈췄다."""
        raw = "<table><tr><td>Revenue</td><td>,</td><td>1,200</td><td>1,000</td></tr></table>"
        self.assertEqual([("Revenue", [1200, 1000])], [pt.row_split(r) for t in pt.tables(raw) for r in t])


if __name__ == "__main__":
    unittest.main()
