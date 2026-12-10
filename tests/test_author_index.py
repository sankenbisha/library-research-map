import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from tools.author_index import ingest

class AuthorIndexTest(unittest.TestCase):
    def test_filter_duplicate_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'input.jsonl'
            rows = [dict(ndl_id=str(i), year=y, title='Synthetic', doi='https://doi.org/10.0000/TEST', authors=[dict(name='Ａ B', authority_id='test')]) for i,y in [(1,2009),(2,2010),(2,2010),(3,2020)]]
            p.write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf-8')
            with sqlite3.connect(':memory:') as db:
                self.assertEqual(ingest(db,p,batch=2),3)
                self.assertEqual(ingest(db,p,batch=2),0)
                self.assertEqual(db.execute('SELECT count(*) FROM work').fetchone()[0],2)
                self.assertEqual(db.execute('SELECT name_key,authority_id FROM mention ORDER BY ndl_id').fetchall(), [('ab','test'),('ab','test')])
                self.assertEqual(db.execute('SELECT DISTINCT doi FROM work').fetchall(), [('10.0000/test',)])
                self.assertEqual(db.execute('SELECT line FROM checkpoint').fetchone()[0],4)

if __name__ == '__main__':
    unittest.main()
