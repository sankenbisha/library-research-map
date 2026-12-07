import unittest, xml.etree.ElementTree as ET
from extract_ndl_snapshot import parse_record
class SnapshotTest(unittest.TestCase):
    def test_provider_and_nested_publication_fields(self):
        r=ET.fromstring('''<record xmlns="http://www.openarchives.org/OAI/2.0/" xmlns:n="http://ndl.go.jp/dcndl/terms/" xmlns:d="http://purl.org/dc/terms/" xmlns:r="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:f="http://xmlns.com/foaf/0.1/"><header><setSpec>zassaku</setSpec><setSpec>jstage</setSpec></header><metadata><r:RDF><n:BibResource r:about="https://ndlsearch.ndl.go.jp/books/R000000004-I123456789-00#material"><d:title><r:Description><r:value>試験記事</r:value><n:transcription>シケン</n:transcription></r:Description></d:title><d:creator><f:Agent><f:name>試験著者</f:name></f:Agent></d:creator><d:issued>2025-05</d:issued><n:publicationName><r:Description><r:value>大学図書館研究</r:value><n:publicationVolume>10</n:publicationVolume><n:number>2</n:number><n:pageRange>1-5</n:pageRange></r:Description></n:publicationName></n:BibResource><n:BibResource r:about="https://ndlsearch.ndl.go.jp/books/R000000016-I987654321"><d:title>Excluded</d:title><n:publicationName>大学図書館研究</n:publicationName></n:BibResource></r:RDF></metadata></record>''')
        rows=parse_record(r)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['title'],'試験記事')
        self.assertEqual(rows[0]['authors'],['試験著者'])
        self.assertEqual(rows[0]['year'],2025)
        self.assertEqual(rows[0]['pages'],'1-5')
