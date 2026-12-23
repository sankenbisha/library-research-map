-- Apply inside one transaction after refresh_candidates.py has installed its NDL views.
-- Only public code belongs here. Queries and results are private Neon rows.
CREATE OR REPLACE FUNCTION library_research_map.search_stages_v1()
RETURNS text[] LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT ARRAY['web','researchmap','jstage','cinii_person','cinii_works',
               'irdb','kaken','openalex','crossref']::text[]
$$;
-- next statement
CREATE TABLE IF NOT EXISTS library_research_map.person_search_step_v1 (
  step_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name_key text NOT NULL CHECK (name_key <> ''),
  person_label text NOT NULL,
  seed_source_id text,
  stage text NOT NULL CHECK(stage = ANY(library_research_map.search_stages_v1())),
  method text NOT NULL CHECK(method IN ('web','native','site')),
  verdict text NOT NULL CHECK(verdict IN ('pending','verified','excluded','retry')),
  search_query text NOT NULL CHECK(btrim(search_query)<>''),
  note text NOT NULL CHECK(btrim(note)<>''),
  evidence_url text CHECK(evidence_url ~ '^https?://[^[:space:]]+$'),
  checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  retry_at timestamptz,
  search_id bigint UNIQUE REFERENCES library_research_map.person_search_history(search_id),
  person_id bigint REFERENCES library_research_map.person_identity(person_id),
  CHECK((stage='web')=(method='web')),
  CHECK((verdict='retry')=(retry_at IS NOT NULL)),
  CHECK((verdict='retry')=(search_id IS NULL)),
  CHECK((verdict='verified')=(person_id IS NOT NULL)),
  CHECK(verdict NOT IN ('verified','excluded') OR evidence_url IS NOT NULL)
);
-- next statement
CREATE UNIQUE INDEX IF NOT EXISTS person_search_once_v1
ON library_research_map.person_search_step_v1(name_key,stage) WHERE verdict <> 'retry';
-- next statement
CREATE INDEX IF NOT EXISTS person_search_latest_v1
ON library_research_map.person_search_step_v1(name_key,step_id DESC);
-- next statement
-- A name key is a unit of discovery, never a claim of identity.
-- Historical pending rows have no structured provider record. Use them only
-- as leads for researchmap, never assign them a fabricated provider hit.
CREATE OR REPLACE VIEW library_research_map.person_search_next_v1 AS
WITH latest AS MATERIALIZED (
  SELECT DISTINCT ON (name_key) name_key, person_label, seed_source_id,
    stage, verdict, retry_at, checked_at, note
  FROM library_research_map.person_search_step_v1 ORDER BY name_key, step_id DESC
), old_history AS (
  SELECT DISTINCT ON (library_research_map.review_key_v1(person_label))
    library_research_map.review_key_v1(person_label) name_key,
    person_label, outcome, searched_at
  FROM library_research_map.person_search_history
  ORDER BY library_research_map.review_key_v1(person_label),search_id DESC
), known AS (
  SELECT library_research_map.review_key_v1(display_name) k
  FROM library_research_map.person_identity WHERE review_status='verified'
  UNION SELECT library_research_map.review_key_v1(person_label)
  FROM library_research_map.person_evidence WHERE review_status='verified'
), resume AS (
  SELECT s.name_key, s.person_label, s.seed_source_id,
    CASE WHEN s.verdict='retry' THEN s.stage ELSE
      (library_research_map.search_stages_v1())[array_position(library_research_map.search_stages_v1(),s.stage)+1]
    END next_stage, s.checked_at last_check, s.note last_note
  FROM latest s WHERE s.verdict='pending' OR
    (s.verdict='retry' AND s.retry_at <= now())
  UNION ALL
  SELECT h.name_key, h.person_label, NULL::text, 'researchmap', h.searched_at, h.outcome
  FROM old_history h
  WHERE h.outcome ~* '^(pending|保留)|のため保留' AND h.name_key <> ''
    AND NOT EXISTS (SELECT FROM latest s WHERE s.name_key=h.name_key)
)
SELECT 'resume'::text lane, a.name_key, a.person_label, a.seed_source_id AS source_id,
    a.next_stage, a.last_check, a.last_note, NULL::int priority,
    NULL::int publication_year, NULL::bigint occurrences
FROM resume a WHERE a.next_stage IS NOT NULL AND NOT EXISTS (SELECT FROM known WHERE k=a.name_key)
UNION ALL
SELECT 'new', n.name_key, n.person_label, n.source_id, 'web', NULL, NULL,
       n.priority, n.publication_year, n.occurrences
FROM library_research_map.ndl_queue_v1 n
WHERE NOT EXISTS (SELECT FROM latest s WHERE s.name_key=n.name_key);
-- next statement
-- Commit one reviewed result. The caller decides from evidence. A retry
-- never enters the legacy history, and replay returns the original step ID.
CREATE OR REPLACE FUNCTION library_research_map.record_search_v1(
  p_label text, p_stage text, p_query text, p_verdict text, p_note text,
  p_url text DEFAULT NULL, p_method text DEFAULT 'web',
  p_institution text DEFAULT NULL, p_department text DEFAULT NULL,
  p_role text DEFAULT NULL, p_temporal text DEFAULT NULL, p_kind text DEFAULT NULL,
  p_retry_at timestamptz DEFAULT NULL
) RETURNS bigint LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,library_research_map AS $$
DECLARE
  k text := review_key_v1(p_label);
  task record;
  prev record;
  pid bigint;
  eid bigint;
  hid bigint;
  sid bigint;
BEGIN
  IF k IS NULL OR k='' OR p_stage IS NULL OR p_verdict IS NULL THEN
    RAISE EXCEPTION 'Missing review parameters';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('person-search:'||k,0));
  SELECT * INTO prev FROM person_search_step_v1
    WHERE name_key=k AND stage=p_stage ORDER BY step_id DESC LIMIT 1;
  IF FOUND AND (prev.verdict <> 'retry' OR prev.retry_at > now()) THEN
    IF (prev.person_label,prev.verdict,prev.search_query,prev.note,prev.evidence_url,prev.method)
         IS NOT DISTINCT FROM (p_label,p_verdict,p_query,p_note,p_url,p_method) THEN
      IF prev.verdict='verified' AND NOT EXISTS (
        SELECT FROM person_evidence_link l JOIN person_evidence e USING(evidence_id)
        JOIN evidence_affiliation f USING(evidence_id)
        WHERE l.person_id=prev.person_id AND e.source_url=p_url AND f.source_url=p_url
          AND (e.institution,f.department,f.role_label,f.temporal_status,e.evidence_kind)
           IS NOT DISTINCT FROM (p_institution,p_department,p_role,p_temporal,p_kind)
      ) THEN
        RAISE EXCEPTION 'Conflicting affiliation on replay';
      END IF;
      RETURN prev.step_id;
    END IF;
    RAISE EXCEPTION 'Conflicting result or cooldown active';
  END IF;
  SELECT * INTO STRICT task FROM person_search_next_v1
    WHERE name_key=k AND person_label=p_label AND next_stage=p_stage;
  IF p_verdict='retry' THEN
    IF p_retry_at IS NULL OR p_retry_at<=now() THEN
      RAISE EXCEPTION 'Retry requires a future timestamp';
    END IF;
  ELSE
    IF p_verdict='verified' THEN
      IF nullif(btrim(p_institution),'') IS NULL OR nullif(btrim(p_department),'') IS NULL
         OR nullif(btrim(p_kind),'') IS NULL OR p_temporal IS NULL
         OR nullif(btrim(p_url),'') IS NULL THEN
        RAISE EXCEPTION 'Missing affiliation evidence';
      END IF;
      IF EXISTS (SELECT FROM person_identity WHERE review_key_v1(display_name)=k)
         OR EXISTS (SELECT FROM person_evidence WHERE review_status='verified'
                    AND review_key_v1(person_label)=k) THEN
        RAISE EXCEPTION 'Resolve possible duplicate manually';
      END IF;
      INSERT INTO person_identity(display_name,review_status)
        VALUES (p_label,'verified') RETURNING person_id INTO pid;
      INSERT INTO person_evidence(person_label,institution,role_label,source_url,evidence_kind,review_status,observed_on)
        VALUES(p_label,p_institution,concat_ws(' ',p_department,p_role),p_url,p_kind,
               'verified',(now() AT TIME ZONE 'Asia/Tokyo')::date) RETURNING evidence_id INTO eid;
      INSERT INTO person_evidence_link(person_id,evidence_id) VALUES(pid,eid);
      INSERT INTO evidence_affiliation(evidence_id,institution,department,role_label,source_url,temporal_status)
        VALUES(eid,p_institution,p_department,p_role,p_url,p_temporal);
    END IF;
    INSERT INTO person_search_history(person_label,query,outcome,source_url)
      VALUES (p_label,p_query,p_verdict||': ['||p_stage||'/'||p_method||'] '||p_note,p_url)
      RETURNING search_id INTO hid;
  END IF;
  INSERT INTO person_search_step_v1(name_key,person_label,seed_source_id,stage,
    method,verdict,search_query,note,evidence_url,retry_at,search_id,person_id)
    VALUES(k,p_label,task.source_id,p_stage,p_method,p_verdict,p_query,p_note,
           p_url,p_retry_at,hid,pid) RETURNING step_id INTO sid;
  RETURN sid;
END $$;
-- next statement
REVOKE ALL ON library_research_map.person_search_step_v1, library_research_map.person_search_next_v1 FROM PUBLIC;
-- next statement
REVOKE EXECUTE ON FUNCTION library_research_map.record_search_v1(text,text,text,text,text,text,text,text,text,text,text,text,timestamptz) FROM PUBLIC;
-- next statement
-- Keep follow-up searches separate from new names in both execution and counts.
-- A limit applies before the bibliography join. No OFFSET is needed.
CREATE OR REPLACE FUNCTION library_research_map.search_batch_v1(
  p_new int DEFAULT 10, p_resume int DEFAULT 3
) RETURNS TABLE (
  lane text, person_label text, next_stage text, last_note text,
  source_id text, title text, venue text, publication_year int
) LANGUAGE sql STABLE SECURITY INVOKER
SET search_path=pg_catalog,library_research_map AS $$
  WITH picked AS (
    (SELECT t.* FROM person_search_next_v1 t WHERE t.lane='resume'
     ORDER BY t.last_check, t.name_key LIMIT greatest(0,least(p_resume,100)))
    UNION ALL
    (SELECT t.* FROM person_search_next_v1 t WHERE t.lane='new'
     ORDER BY t.priority DESC,t.publication_year DESC NULLS LAST,t.occurrences DESC,t.name_key
     LIMIT greatest(0,least(p_new,100)))
  )
  SELECT p.lane,p.person_label,p.next_stage,p.last_note,p.source_id,
         b.title,b.venue,b.publication_year
  FROM picked p LEFT JOIN ndl_records b USING(source_id)
  ORDER BY p.lane, p.last_check, p.priority DESC, p.publication_year DESC NULLS LAST,
           p.occurrences DESC, p.name_key
$$;
-- next statement
REVOKE EXECUTE ON FUNCTION library_research_map.search_batch_v1(int,int) FROM PUBLIC;
