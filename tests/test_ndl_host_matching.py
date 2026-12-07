import unittest
import xml.etree.ElementTree as ET
from collect_ndl_weekly import parse_record
class HostMatchingTest(unittest.TestCase):
    def test_host_issn(self):
        r=ET.fromstring('<record xmlns="http://www.loc.gov/MARC21/slim"><controlfield tag="001">test</controlfield><datafield tag="245"><subfield code="a">test article</subfield></datafield><datafield tag="773"><subfield code="x">0385-4000</subfield></datafield></record>')
        self.assertEqual(parse_record(r)['matched_journal'],'図書館雑誌')
    def test_parallel_title(self):
        r=ET.fromstring('<record xmlns="http://www.loc.gov/MARC21/slim"><controlfield tag="001">test</controlfield><datafield tag="245"><subfield code="a">test article</subfield></datafield><datafield tag="773"><subfield code="t">大学図書館研究 = Journal of college and university libraries</subfield></datafield></record>')
        self.assertEqual(parse_record(r)['matched_journal'],'大学図書館研究')
