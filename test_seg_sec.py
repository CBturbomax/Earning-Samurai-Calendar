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


class SameBasis(unittest.TestCase):
    """**누계는 같은 기준끼리 뺀다**(12/24). 연간은 두 해 뒤 10-K 까지 고쳐 싣고 아홉 달은 한 해 뒤 10-Q 에서 끝나,
    칸마다 '가장 나중 서류'를 고르면 새 기준 연간에서 옛 기준 아홉 달을 빼게 된다."""

    def raw(self, cells):
        out = {}
        for (end, q), vs in cells.items():
            for filed, v in vs:
                out[(end, q)] = S.keep_ver(out.get((end, q)), v, filed)
        return out

    def test_microsoft_2023(self):
        """생산성: 9개월 510 은 두 번 같게 실렸고, 연간은 693 → (FY25 10-K 가 고쳐 낸) 942."""
        r = self.raw({("20230331", 3): [("20230425", 510), ("20240425", 510)],
                      ("20230630", 4): [("20230727", 693), ("20240730", 693), ("20250730", 942)]})
        self.assertEqual({"20230630": 183}, S.quarterly(r))

    def test_both_recast_together(self):
        """이듬해 10-Q 와 10-K 가 함께 고쳐 냈으면 고친 것끼리 — 앞뒤 분기도 고친 값이다."""
        r = self.raw({("20230930", 3): [("20231101", 300), ("20241101", 210)],
                      ("20231231", 4): [("20240215", 420), ("20250215", 300)]})
        self.assertEqual({"20231231": 90}, S.quarterly(r))

    def test_annual_not_recast_yet(self):
        """아홉 달만 고쳐 나오고 10-K 는 아직이면 옛 것끼리 뺀다(420 − 300). 섞으면 210 이 된다."""
        r = self.raw({("20250930", 3): [("20251101", 300), ("20261101", 210)], ("20251231", 4): [("20260215", 420)]})
        self.assertEqual({"20251231": 120}, S.quarterly(r))

    def test_no_pair_and_changed_annual_is_left_blank(self):
        r = self.raw({("20210930", 3): [("20211101", 300)], ("20211231", 4): [("20230215", 420), ("20240215", 500)]})
        self.assertEqual({}, S.quarterly(r))

    def test_order_of_reading_does_not_matter(self):
        cells = {("20230331", 3): [("20230425", 510), ("20240425", 510)], ("20230630", 4): [("20230727", 693), ("20250730", 942)]}
        back = {k: v[::-1] for k, v in cells.items()}
        self.assertEqual(S.quarterly(self.raw(cells)), S.quarterly(self.raw(back)))

    def test_renamed_member_keeps_both_histories(self):
        a, b = self.raw({("20230930", 3): [("20231101", 300)]}), self.raw({("20230930", 3): [("20241101", 300)], ("20231231", 4): [("20250215", 420)]})
        got = S.merge_members({"DataCenter": {"T": a}, "Datacenter": {"T": b}})
        self.assertEqual(1, len(got))
        self.assertEqual({"20231231": 120}, S.quarterly(next(iter(got.values()))["T"]))


if __name__ == "__main__":
    unittest.main()
