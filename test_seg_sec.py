"""SEC 자료에서 사업부 매출을 읽는 규칙 — 아래 축 행을 더할 때. 벌크(scrape_seg_sec.scan)와 서류 한 장(scrape_seg_edgar.parse_instance)."""
import io
import unittest
import zipfile

import scrape_seg_edgar as E
import scrape_seg_sec as S

TAG = "RevenueFromContractWithCustomerExcludingAssessedTax"


def blob(rows):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("sub.txt", "adsh\tcik\tform\tfiled\nA1\t7\t10-Q\t20260430\nA2\t7\t10-Q\t20260730\n")
        z.writestr("num.txt", "adsh\ttag\tversion\tddate\tqtrs\tuom\tsegments\tcoreg\tvalue\tfootnote\n" + "".join(
            f"{a}\t{TAG}\tus-gaap\t{d}\t1\tUSD\t{s}\t\t{v}\t\n" for a, d, s, v in rows))
    return b.getvalue()


def read(rows):
    facts, pairs = {}, {}
    S.scan(blob(rows), {7}, facts, pairs)
    return {(m, k[0]): v[0] for m, tags in pairs.get(7, {}).get("BusinessSegments", {}).get("Geographical", {}).items() for k, v in tags[TAG].items()}


class PairTest(unittest.TestCase):
    def test_gross_and_external_table_are_not_added(self):
        """엠코 — 같은 서류에 부문 합계(OperatingSegments)와 외부 매출이 같은 태그로 실린다. 더하면 두 배다. 외부 매출이 이긴다."""
        gross, ext = "BusinessSegments=Elec;ConsolidationItems=OperatingSegments;Geographical=US;", "BusinessSegments=Elec;Geographical=US;"
        self.assertEqual(read([("A1", "20260331", gross, 455.8), ("A1", "20260331", ext, 454.8)]), {("Elec", "20260331"): 454.8})
        self.assertEqual(read([("A1", "20260331", ext, 454.8), ("A1", "20260331", gross, 455.8)]), {("Elec", "20260331"): 454.8})

    def test_different_regions_are_added(self):
        rows = [("A1", "20260331", "BusinessSegments=Up;Geographical=US;", 30.0), ("A1", "20260331", "BusinessSegments=Up;Geographical=NonUs;", 12.0)]
        self.assertEqual(read(rows), {("Up", "20260331"): 42.0})

    def test_mixed_marks_replace_only_their_own_region(self):
        rows = [("A1", "20260331", "BusinessSegments=Up;ConsolidationItems=OperatingSegments;Geographical=US;", 33.0),
                ("A1", "20260331", "BusinessSegments=Up;Geographical=NonUs;", 12.0), ("A1", "20260331", "BusinessSegments=Up;Geographical=US;", 30.0)]
        self.assertEqual(read(rows), {("Up", "20260331"): 42.0})

    def test_later_filing_starts_over(self):
        s = "BusinessSegments=Up;Geographical=US;"
        self.assertEqual(read([("A1", "20260331", s, 30.0), ("A2", "20260331", s, 31.0)]), {("Up", "20260331"): 31.0})


def inst(rows):
    """(문맥 이름, [(축, 값)…], 태그, 값) 들로 작은 인스턴스를 만든다."""
    x = ['<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:us-gaap="http://fasb.org/us-gaap/2026">']
    for i, (dims, _, _) in enumerate(rows):
        x.append(f'<context id="c{i}"><entity><segment>' + "".join(f'<xbrldi:explicitMember dimension="{a}">{m}</xbrldi:explicitMember>' for a, m in dims)
                 + '</segment></entity><period><startDate>2026-07-01</startDate><endDate>2026-09-30</endDate></period></context>')
    x += [f'<us-gaap:{t} contextRef="c{i}" unitRef="u">{v}</us-gaap:{t}>' for i, (_, t, v) in enumerate(rows)]
    return ("".join(x) + "</xbrl>").encode()


class InstanceTest(unittest.TestCase):
    SEG, CON, GEO = "us-gaap:StatementBusinessSegmentsAxis", "srt:ConsolidationItemsAxis", "srt:StatementGeographicalAxis"

    def rows(self, order):
        up = (self.SEG, "x:UpstreamMember")
        r = {"합계": ([up, (self.CON, "us-gaap:OperatingSegmentsMember"), (self.GEO, "country:US")], TAG, 15293),
             "외부": ([up, (self.GEO, "country:US")], TAG, 6048), "해외": ([up, (self.GEO, "us-gaap:NonUsMember")], TAG, 12252)}
        return sorted(f[-1] for f in E.parse_instance(inst([r[k] for k in order])))

    def test_chevron_external_and_gross_tables(self):
        """쉐브론 10-Q — 상류 미국이 외부 6,048 과 부문 합계 15,293 으로 두 번 실린다. 순서가 어떻든 외부 매출만 남아야 더했을 때 18,300 이다."""
        self.assertEqual(self.rows(["합계", "외부", "해외"]), [6048.0, 12252.0])
        self.assertEqual(self.rows(["외부", "해외", "합계"]), [6048.0, 12252.0])

    def test_gross_alone_stays(self):
        self.assertEqual(self.rows(["합계"]), [15293.0])

    def test_solo_rows_are_left_alone(self):
        r = ([(self.SEG, "x:UpstreamMember")], TAG, 5)
        self.assertEqual(len(E.parse_instance(inst([r, r]))), 2)


if __name__ == "__main__":
    unittest.main()
