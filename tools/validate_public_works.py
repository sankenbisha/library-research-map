"""Validate already-public curated metadata; never publish candidate data."""
import json
import sqlite3
import tempfile
from pathlib import Path

def load(db, records):
    db.execute("CREATE TABLE IF NOT EXISTS works(doi TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    before = db.execute("SELECT count(*) FROM works").fetchone()[0]
    for r in records:
        doi = r["doi"].strip().lower().removeprefix("https://doi.org/")
        if not doi or not r["authors"]:
            raise ValueError("Missing DOI or authors")
        db.execute("INSERT OR IGNORE INTO works VALUES (?,?)",
                   (doi, json.dumps(r, ensure_ascii=False)))
    db.commit()
    return db.execute("SELECT count(*) FROM works").fetchone()[0] - before

def main():
    path = Path(__file__).resolve().parents[1] / "docs/data/pilot-works.json"
    records = json.loads(path.read_text(encoding="utf-8"))["records"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "public.sqlite"
        with sqlite3.connect(path) as db:
            added = load(db, records)
        db.close()
        with sqlite3.connect(path) as db:
            replay = load(db, records)
            total = db.execute("SELECT count(*) FROM works").fetchone()[0]
        db.close()
        assert added == total == len(records)
        assert replay == 0
    print(json.dumps({"works": total, "replay_added": replay,
        "author_labels": len({(a["university"], "".join(a["name"].split())) for r in records for a in r["authors"]}),
        "universities": len({a["university"] for r in records for a in r["authors"]})}))
if __name__ == "__main__":
    main()
