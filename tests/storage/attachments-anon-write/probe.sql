-- usage: psql -v who=anon|authenticated|service_role -v tag=...
\set ON_ERROR_STOP 0
SET request.jwt.claim.role = :'who';
SET ROLE :who;
SELECT :'tag' AS tag, :'who' AS who, count(*) AS visible FROM storage.objects WHERE bucket_id='attachments';
INSERT INTO storage.objects(bucket_id,name) VALUES ('attachments','board/z/'||:'who'||'_'||:'tag'||'.txt');
INSERT INTO storage.objects(bucket_id,name) VALUES ('attachments','2026-12/'||:'who'||'_'||:'tag'||'.pdf');
WITH d AS (DELETE FROM storage.objects WHERE bucket_id='attachments' AND name LIKE '%'||:'who'||'_'||:'tag'||'%' RETURNING 1) SELECT :'who' AS who, 'deleted_own' AS what, count(*) FROM d;
RESET ROLE;
