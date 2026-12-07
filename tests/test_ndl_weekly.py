import io, unittest, zipfile
from collect_ndl_weekly import extract
class WeeklyTest(unittest.TestCase):
    def test_extract(self):
        xml='''<collection xmlns="http://www.loc.gov/MARC21/slim">
        <record><leader>00000nam a2200000   4500</leader><controlfield tag="001">123</controlfield><datafield tag="022"><subfield code="a">0386-0507</subfield></datafield><datafield tag="245"><subfield code="a">試験記事</subfield></datafield><datafield tag="720"><subfield code="a">試験著者</subfield></datafield><datafield tag="363"><subfield code="i">2025</subfield></datafield><datafield tag="773"><subfield code="t">大学図書館研究</subfield></datafield></record>
        <record><leader>00000dam a2200000   4500</leader><controlfield tag="001">456</controlfield><datafield tag="022"><subfield code="a">0386-0507</subfield></datafield><datafield tag="245"><subfield code="a">Deleted</subfield></datafield></record>
        <record><controlfield tag="001">789</controlfield><datafield tag="245"><subfield code="a">Other</subfield></datafield><datafield tag="773"><subfield code="t">大学図書館研究会ニュース</subfield></datafield></record>
        </collection>'''
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('test.xml',xml.encode())
        r=extract(b.getvalue())
        self.assertEqual(r['scanned'],3)
        self.assertEqual(r['deleted_skipped'],1)
        self.assertEqual(len(r['records']),1)
        self.assertEqual(r['records'][0]['authors'],['試験著者'])
        self.assertEqual(r['records'][0]['year'],2025)
