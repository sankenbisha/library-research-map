-- Apply once to the existing private Library Research Map schema.
-- Supply a JSON array of manually reviewed author rows to save_reviewed_articles_v1.
-- One call per transaction, up to 100 authors. Use an explicit verified person_id
-- for existing people. A missing ID means a reviewed new identity.
-- Exact title/year/author required for optional ndl_id. Keep missing DOI null.
-- Use article_review_v1 directly for pending, other_affiliation or print rows.
-- One row per author and canonical article URL. Never publish the review tables.
BEGIN;
SET LOCAL search_path=library_research_map,pg_catalog;

CREATE TABLE IF NOT EXISTS article_review_v1(
 source_url text NOT NULL, author_name text NOT NULL, journal text NOT NULL, volume text, issue text, pub_year int NOT NULL, pages text, title text NOT NULL, doi text, article_type text NOT NULL, institution text, department text, person_id bigint REFERENCES person_identity, ndl_id text REFERENCES ndl_records(source_id), decision text NOT NULL CHECK(decision IN ('verified','pending','print','other_affiliation')), note text NOT NULL, checked_at timestamptz DEFAULT now(), PRIMARY KEY(source_url,author_name), CHECK(decision <> 'verified' OR (person_id IS NOT NULL AND institution IS NOT NULL AND department IS NOT NULL)), CHECK(doi is null or doi ~ '^10\.[0-9]+/.+'));

CREATE VIEW print_check_v1 AS SELECT journal,volume,issue,pub_year,pages,title,author_name,note,source_url,doi FROM article_review_v1 WHERE decision='print' ORDER BY journal,pub_year,substring(volume from '[0-9]+')::int,substring(issue from '[0-9]+')::int,substring(pages from '[0-9]+')::int;

CREATE VIEW journal_queue_v1 AS SELECT n.source_id,n.title,n.venue,n.publication_year,n.doi,n.metadata->'authors' AS authors FROM ndl_records n WHERE n.venue ~* '^(情報の科学と技術|library and information science([ .:=]|$))' AND NOT EXISTS (SELECT 1 FROM article_review_v1 a WHERE a.ndl_id=n.source_id AND a.decision IN ('verified','other_affiliation','print') AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements_text(n.metadata::jsonb->'authors') x(name) WHERE NOT EXISTS (SELECT 1 FROM article_review_v1 b WHERE b.ndl_id=n.source_id AND review_key_v1(b.author_name)=review_key_v1(x.name) AND b.decision<>'pending')));

CREATE FUNCTION library_research_map.save_reviewed_articles_v1(payload jsonb) RETURNS integer
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,library_research_map,pg_temp AS $fn$
DECLARE saved integer;
BEGIN
 IF jsonb_typeof(payload) IS DISTINCT FROM 'array' OR jsonb_array_length(payload)>100 THEN RAISE EXCEPTION 'Expected up to 100 reviewed authors'; END IF;
 LOCK TABLE person_identity,person_evidence IN SHARE ROW EXCLUSIVE MODE;
 CREATE TEMP TABLE incoming ON COMMIT DROP AS SELECT source_url,author_name,journal,volume,issue,pub_year,pages,title,doi,article_type,institution,department,person_id,ndl_id,decision,note FROM article_review_v1 WITH NO DATA;
 INSERT INTO incoming SELECT source_url,author_name,journal,volume,issue,pub_year,pages,title,lower(doi),article_type,institution,department,person_id,ndl_id,decision,note FROM jsonb_populate_recordset(NULL::article_review_v1,payload) x
 WHERE NOT EXISTS(SELECT FROM article_review_v1 a WHERE a.source_url=x.source_url AND a.author_name=x.author_name AND a.doi IS NOT DISTINCT FROM lower(x.doi) AND a.decision=x.decision AND a.title=x.title AND a.institution IS NOT DISTINCT FROM x.institution AND a.department IS NOT DISTINCT FROM x.department AND (x.person_id IS NULL OR a.person_id=x.person_id) AND a.ndl_id IS NOT DISTINCT FROM x.ndl_id);
 IF EXISTS(SELECT FROM incoming WHERE decision IS DISTINCT FROM 'verified' OR source_url NOT LIKE 'https://%' OR btrim(author_name)='' OR btrim(note)='' OR btrim(department)='' OR btrim(institution)='') THEN RAISE EXCEPTION 'Verified rows only'; END IF;
 IF EXISTS (SELECT FROM incoming i WHERE (i.person_id IS NULL AND (EXISTS(SELECT FROM person_identity p WHERE review_key_v1(p.display_name)=review_key_v1(i.author_name)) OR EXISTS(SELECT FROM person_evidence e WHERE review_key_v1(e.person_label)=review_key_v1(i.author_name)))) OR (i.person_id IS NOT NULL AND NOT EXISTS(SELECT FROM person_identity p WHERE p.person_id=i.person_id AND p.display_name=i.author_name AND p.review_status='verified')) OR (i.ndl_id IS NOT NULL AND NOT EXISTS(SELECT FROM ndl_records n WHERE n.source_id=i.ndl_id AND n.title=i.title AND n.publication_year=i.pub_year AND n.metadata::jsonb->'authors' ? i.author_name))) THEN RAISE EXCEPTION 'Review identity or record'; END IF;
 WITH added AS (INSERT INTO person_identity(display_name,review_status) SELECT DISTINCT author_name,'verified' FROM incoming WHERE person_id IS NULL RETURNING person_id,display_name) UPDATE incoming i SET person_id=a.person_id FROM added a WHERE a.display_name=i.author_name AND i.person_id IS NULL;
 INSERT INTO article_review_v1 SELECT i.*,now() FROM incoming i;
 INSERT INTO person_evidence(person_label,institution,role_label,source_url,evidence_kind,review_status,observed_on) SELECT author_name,institution,department,source_url,'article_affiliation','verified',(now() AT TIME ZONE 'Asia/Tokyo')::date FROM incoming i WHERE NOT EXISTS (SELECT FROM person_evidence e WHERE e.person_label=i.author_name AND e.source_url=i.source_url AND e.institution=i.institution);
 CREATE TEMP TABLE matched ON COMMIT DROP AS SELECT i.*,e.evidence_id FROM incoming i JOIN person_evidence e ON e.person_label=i.author_name AND e.source_url=i.source_url AND e.institution=i.institution AND e.review_status='verified' AND e.role_label=i.department;
 IF (SELECT count(*) FROM matched)<>(SELECT count(*) FROM incoming) OR EXISTS(SELECT FROM matched m JOIN person_evidence_link l USING(evidence_id) WHERE l.person_id<>m.person_id) THEN RAISE EXCEPTION 'Review evidence'; END IF;
 INSERT INTO person_evidence_link(person_id,evidence_id) SELECT person_id,evidence_id FROM matched ON CONFLICT DO NOTHING;
 INSERT INTO evidence_affiliation(evidence_id,institution,department,source_url,temporal_status) SELECT evidence_id,institution,department,source_url,'at_publication' FROM matched ON CONFLICT DO NOTHING;
 INSERT INTO evidence_work(evidence_id,doi,title,publication_year,source_url) SELECT evidence_id,doi,title,pub_year,source_url FROM matched WHERE doi IS NOT NULL ON CONFLICT DO NOTHING;
 INSERT INTO verified_ndl_work_v1(person_id,source_id,evidence_id,doi,source_url) SELECT person_id,ndl_id,evidence_id,doi,source_url FROM matched WHERE ndl_id IS NOT NULL ON CONFLICT DO NOTHING;
 SELECT count(*) INTO saved FROM matched;
 RETURN saved;
END $fn$;
REVOKE EXECUTE ON FUNCTION library_research_map.save_reviewed_articles_v1(jsonb) FROM PUBLIC;
COMMIT;
