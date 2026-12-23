"""Private review indexes for the NDL corpus. No automatic attribution.

Run with LRM_DATABASE_URL set. The queue is live against review history;
the two materialized views are refreshed together. Name keys only group
searches. For homonyms, inspect ndl_authors and the individual source IDs.
Change version suffixes for materialized view definition changes.
"""
import os
import sys
from pathlib import Path

STEPS = (
    """SET LOCAL statement_timeout = '90s'""",
    """SET LOCAL search_path = pg_catalog, library_research_map""",
    """SELECT pg_advisory_xact_lock(hashtextextended('library_research_map.queue_v1',0))""",
    """CREATE OR REPLACE FUNCTION library_research_map.review_key_v1(label text)
RETURNS text LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
SET search_path = pg_catalog
AS $$ SELECT lower(regexp_replace(normalize(label,NFKC),'[[:space:]　]+','','g')) $$""",
    """CREATE MATERIALIZED VIEW IF NOT EXISTS library_research_map.ndl_names_v1 AS
WITH scored AS MATERIALIZED (
  SELECT source_id, publication_year,
    CASE
      WHEN title ~ '大学(附属|付属|中央)?図書館|機関リポジトリ|大学図書館員' THEN 4
      WHEN split_part(venue,' / ',1) ~ '大学(附属|付属|中央)?図書館|医学図書館|大学図書館研究' THEN 3
      WHEN title ~ '図書館|レファレンスサービス|図書職員|学術情報流通|蔵書構築' THEN 2
      WHEN split_part(venue,' / ',1) ~ '図書館|^情報の科学と技術|^カレントアウェアネス' THEN 1
      ELSE 0
    END AS priority
  FROM ndl_records
), ranked AS (
  SELECT review_key_v1(a.name) AS name_key, a.name, a.source_id, a.ordinal,
         s.priority, s.publication_year
  FROM ndl_authors a JOIN scored s USING(source_id)
)
SELECT DISTINCT ON (name_key) name_key, name AS person_label,
       source_id, priority, publication_year, count(*) OVER (PARTITION BY name_key) AS occurrences
FROM ranked WHERE name_key <> ''
ORDER BY name_key, priority DESC, publication_year DESC NULLS LAST, source_id, ordinal
WITH NO DATA""",
    """REFRESH MATERIALIZED VIEW library_research_map.ndl_names_v1""",
    """CREATE UNIQUE INDEX IF NOT EXISTS ndl_names_v1_key ON library_research_map.ndl_names_v1(name_key)""",
    """CREATE INDEX IF NOT EXISTS ndl_names_v1_order ON library_research_map.ndl_names_v1
(priority DESC, publication_year DESC NULLS LAST, occurrences DESC, name_key)""",
    """CREATE OR REPLACE VIEW library_research_map.ndl_queue_v1 AS
WITH seen AS (
  SELECT review_key_v1(display_name) AS k FROM person_identity
  UNION
  SELECT review_key_v1(person_label) FROM person_search_history
  WHERE outcome <> '' AND outcome !~* '^(error|failed|timeout|検索エラー)'
  UNION
  SELECT review_key_v1(person_label) FROM person_evidence WHERE review_status='verified'
)
SELECT n.* FROM ndl_names_v1 n
WHERE NOT EXISTS (SELECT FROM seen WHERE k=n.name_key)
ORDER BY priority DESC, publication_year DESC NULLS LAST, occurrences DESC, name_key""",
    """CREATE MATERIALIZED VIEW IF NOT EXISTS library_research_map.ndl_work_review_v1 AS
WITH people AS (
  SELECT person_id, review_key_v1(display_name) AS k
  FROM person_identity WHERE review_status='verified'
  UNION
  SELECT l.person_id, review_key_v1(e.person_label)
  FROM person_evidence_link l JOIN person_evidence e USING(evidence_id)
  JOIN person_identity p USING(person_id)
  WHERE e.review_status='verified' AND p.review_status='verified'
), works AS MATERIALIZED (
  SELECT DISTINCT l.person_id, nullif(lower(trim(w.doi)),'') AS doi,
         nullif(review_key_v1(w.title),'') AS title_key, w.publication_year
  FROM evidence_work w JOIN person_evidence_link l USING(evidence_id)
  JOIN person_evidence e USING(evidence_id) JOIN person_identity p USING(person_id)
  WHERE e.review_status='verified' AND p.review_status='verified'
), hits AS (
  SELECT p.person_id, a.source_id, 1 AS strength FROM ndl_authors a
  JOIN people p ON review_key_v1(a.name)=p.k AND p.k<>''
  UNION ALL
  SELECT w.person_id, r.source_id, 2 FROM ndl_records r JOIN works w
    ON r.publication_year=w.publication_year AND review_key_v1(r.title)=w.title_key
  UNION ALL
  SELECT w.person_id, r.source_id, 3 FROM ndl_records r JOIN works w
    ON lower(trim(r.doi))=w.doi
)
SELECT person_id, source_id, bool_or(strength=1) AS name_match,
       bool_or(strength=2) AS title_year_match, bool_or(strength=3) AS doi_match
FROM hits GROUP BY person_id, source_id
WITH NO DATA""",
    """REFRESH MATERIALIZED VIEW library_research_map.ndl_work_review_v1""",
    """CREATE UNIQUE INDEX IF NOT EXISTS ndl_work_review_v1_key ON library_research_map.ndl_work_review_v1(person_id,source_id)""",
    """SELECT (SELECT count(*) FROM ndl_names_v1) AS names,
 (SELECT count(*) FROM ndl_queue_v1) AS remaining,
 (SELECT count(*) FROM ndl_queue_v1 WHERE priority>0) AS prioritized,
 count(*) AS suggestions, count(*) FILTER (WHERE title_year_match OR doi_match) AS work_hits
 FROM ndl_work_review_v1""",
)


def main():
    import psycopg

    url = os.environ["LRM_DATABASE_URL"]
    with psycopg.connect(url, connect_timeout=15, sslmode="require") as conn:
        for i, sql in enumerate(STEPS, 1):
            print("Refresh step", i, flush=True)
            cursor = conn.execute(sql)
        totals = cursor.fetchone()
        # Keep the search ledger across NDL refreshes. Reinstall only
        # additive schema objects in the same transaction as the snapshot.
        migration = Path(__file__).with_name("person_search.sql").read_text(encoding="utf-8")
        for statement in migration.split("\n-- next statement\n"):
            conn.execute(statement)
        if not totals or not (totals[0] >= totals[1] >= totals[2] >= 0
                              and totals[3] >= totals[4] >= 0):
            raise RuntimeError("Invalid totals")

    # Reconnect to verify committed results. The live queue can change
    # between transactions, so compare only the materialized counts.
    with psycopg.connect(url, connect_timeout=15, sslmode="require") as check:
        check.execute("SET TRANSACTION READ ONLY")
        check.execute(STEPS[1])
        row = check.execute(STEPS[-1]).fetchone()
        if row[0] != totals[0] or row[3:] != totals[3:]:
            raise RuntimeError("Counts changed")
        # No person labels, queries, evidence links or DSNs in public logs.
        stats = check.execute("""
          SELECT count(*), count(DISTINCT name_key),
                 count(*) FILTER (WHERE lane='new'),
                 count(*) FILTER (WHERE lane='resume'),
                 count(*) FILTER (WHERE next_stage IS NULL OR
                     NOT (next_stage=ANY(search_stages_v1())))
          FROM person_search_next_v1
        """).fetchone()
        if stats[0] != stats[1] or stats[0] != stats[2]+stats[3] or stats[4]:
            raise RuntimeError("Search queue invariant failed")
        sample = check.execute("""
          SELECT count(*),count(DISTINCT review_key_v1(person_label))
          FROM search_batch_v1(10,3)
        """).fetchone()
        if sample[0] != sample[1] or sample[0] > 13:
            raise RuntimeError("Search batch invariant failed")
        print("New and resumable names:", stats[2], stats[3])
        print("Names, available, prioritized, review pairs, title/year or DOI:", *row)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Refresh failed:", type(exc).__name__, getattr(exc, "sqlstate", None))
        sys.exit(1)
