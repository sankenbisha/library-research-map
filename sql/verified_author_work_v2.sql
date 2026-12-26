BEGIN;
-- Private, read-only counts. Preserve raw evidence and never fabricate a DOI.
CREATE VIEW library_research_map.verified_author_work_v2 AS
WITH raw AS (
 SELECT l.person_id,w.doi,w.title,w.publication_year AS yr,w.source_url,
        NULL::text AS ndl_id,NULL::text AS venue,NULL::text AS kind,3 AS priority
 FROM library_research_map.evidence_work w
 JOIN library_research_map.person_evidence_link l USING(evidence_id)
 JOIN library_research_map.person_evidence e USING(evidence_id)
 WHERE e.review_status='verified'
 UNION ALL
 SELECT a.person_id,a.doi,a.title,a.pub_year,a.source_url,a.ndl_id,a.journal,a.article_type,1
 FROM library_research_map.article_review_v1 a WHERE a.decision='verified'
 UNION ALL
 SELECT v.person_id,v.doi,n.title,n.publication_year,v.source_url,v.source_id,n.venue,NULL,2
 FROM library_research_map.verified_ndl_work_v1 v
 JOIN library_research_map.ndl_records n USING(source_id)
 JOIN library_research_map.person_evidence e USING(evidence_id)
 JOIN library_research_map.person_evidence_link l ON l.person_id=v.person_id AND l.evidence_id=v.evidence_id
 WHERE e.review_status='verified'
), base AS (
 SELECT r.*,nullif(regexp_replace(lower(trim(doi)),'^(https?://(dx[.])?doi[.]org/|doi: *)',''),'') AS d,
        nullif(split_part(trim(source_url),'#',1),'') AS url,
        regexp_replace(normalize(lower(title),NFKC),'[[:space:]]+','','g') AS label
 FROM raw r JOIN library_research_map.person_identity p USING(person_id)
 WHERE p.review_status='verified'
), ids AS (
 SELECT b.*,coalesce(ndl_id,CASE WHEN url IS NOT NULL AND min(ndl_id) OVER w=max(ndl_id) OVER w THEN min(ndl_id) OVER w END) AS nid
 FROM base b WINDOW w AS (PARTITION BY url,label,yr)
), resolved AS (
 SELECT i.*,coalesce(d,
   CASE WHEN nid IS NOT NULL AND min(d) OVER n=max(d) OVER n THEN min(d) OVER n END,
   CASE WHEN url IS NOT NULL AND min(d) OVER u=max(d) OVER u THEN min(d) OVER u END) AS canonical_doi
 FROM ids i WINDOW n AS (PARTITION BY nid),u AS (PARTITION BY url,label,yr)
), keyed AS (
 SELECT r.*,coalesce('doi:'||canonical_doi,'ndl:'||nid,
   'url:'||jsonb_build_array(url,label,yr)::text) AS work_key
 FROM resolved r WHERE canonical_doi IS NOT NULL OR nid IS NOT NULL OR url IS NOT NULL
)
SELECT DISTINCT ON (person_id,work_key) person_id,work_key,canonical_doi AS doi,
 title,yr AS publication_year,coalesce(venue,max(venue) OVER (PARTITION BY work_key)) AS venue,
 kind AS article_type,source_url,nid AS ndl_id
FROM keyed ORDER BY person_id,work_key,priority,source_url,title;

CREATE VIEW library_research_map.verified_work_counts_v2 AS
SELECT count(DISTINCT work_key) AS works, count(*) AS author_links,
 count(DISTINCT person_id) AS authors,
 count(DISTINCT work_key) FILTER(WHERE doi IS NOT NULL) AS doi_works,
 count(DISTINCT work_key) FILTER(WHERE doi IS NULL) AS no_doi_works,
 count(*) FILTER(WHERE doi IS NULL) AS no_doi_links
FROM library_research_map.verified_author_work_v2;
COMMIT;
