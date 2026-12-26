-- Apply after article_review_v1.sql. Only ignore the collective suffix when
-- the same record also contains the literal individual name. Keep raw authors.
CREATE OR REPLACE VIEW library_research_map.journal_queue_v1 AS
 SELECT source_id,
    title,
    venue,
    publication_year,
    doi,
    metadata -> 'authors'::text AS authors
   FROM library_research_map.ndl_records n
  WHERE venue ~* '^(情報の科学と技術|library and information science([ .:=]|$))'::text AND NOT (EXISTS ( SELECT 1
           FROM library_research_map.article_review_v1 a
          WHERE a.ndl_id = n.source_id AND (a.decision = ANY (ARRAY['verified'::text, 'other_affiliation'::text, 'print'::text])) AND NOT (EXISTS ( SELECT 1
                   FROM jsonb_array_elements_text(n.metadata -> 'authors'::text) x(name)
                  WHERE NOT (
                     x.name ~ '[ 　]+他$'
                     AND (n.metadata -> 'authors')::jsonb ? regexp_replace(x.name,'[ 　]+他$','')
                   )
                   AND NOT (EXISTS ( SELECT 1
                           FROM library_research_map.article_review_v1 b
                          WHERE b.ndl_id = n.source_id AND library_research_map.review_key_v1(b.author_name) = library_research_map.review_key_v1(x.name) AND b.decision <> 'pending'::text))))));
