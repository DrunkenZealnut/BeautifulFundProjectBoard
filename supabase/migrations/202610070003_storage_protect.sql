-- Mixed legacy bucket is locked down by RLS; approved newsletter assets use a separate public bucket.
-- attachments stays public=true: another app sharing this Supabase project published links to its
-- original files as /object/public/attachments/YYYY-MM/<file>, and a private bucket breaks those URLs.
-- Public-URL downloads bypass RLS, so BFPB keys still in attachments (board/, gallery/, execution/)
-- stay reachable by exact URL until scripts/migrate_evidence.py moves them to private buckets.
-- RLS (list, authenticated download, signed URL creation, writes) admits only:
--  * anyone: read of the other app's top-level month folders (^YYYY-MM/<file>$), read-only;
--  * active BFPB admin: read of registered BFPB keys. Nobody writes to attachments through RLS.
BEGIN;
ALTER TABLE bf.galleries ADD COLUMN IF NOT EXISTS thumbnail_bucket_id text NOT NULL DEFAULT 'attachments';
CREATE TABLE IF NOT EXISTS bf.public_assets (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 source_gallery_id uuid REFERENCES bf.galleries(id) ON DELETE SET NULL,
 project_id uuid REFERENCES bf.projects(id) ON DELETE SET NULL,
 file_path text NOT NULL UNIQUE,
 sha256 text NOT NULL CHECK(sha256 ~ '^[a-f0-9]{64}$'),
 approved_by uuid NOT NULL REFERENCES bf.users(id),
 approved_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE bf.public_assets ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON bf.public_assets FROM PUBLIC,anon,authenticated;
GRANT ALL ON bf.public_assets TO service_role;
GRANT SELECT,INSERT,UPDATE,DELETE ON bf.public_assets TO authenticated;
DROP POLICY IF EXISTS public_assets_read ON bf.public_assets;
CREATE POLICY public_assets_read ON bf.public_assets FOR SELECT TO authenticated USING(bf.has_project_access(project_id));
DROP POLICY IF EXISTS public_assets_admin_write ON bf.public_assets;
CREATE POLICY public_assets_admin_write ON bf.public_assets FOR ALL TO authenticated USING(bf.active_role()='admin')
 WITH CHECK(bf.active_role()='admin' AND approved_by=bf.active_user_id() AND EXISTS(
  SELECT 1 FROM bf.galleries g WHERE g.id=public_assets.source_gallery_id AND g.project_id=public_assets.project_id
   AND g.is_public IS TRUE AND g.category<>'영수증' AND g.execution_id IS NULL
   AND public_assets.file_path LIKE g.project_id::text||'/'||g.id::text||'/%'));

INSERT INTO storage.buckets(id,name,public) VALUES
 ('execution-evidence','execution-evidence',false),('project-files','project-files',false),
 ('organization-private','organization-private',false),('newsletter-assets','newsletter-assets',true)
 ON CONFLICT(id) DO UPDATE SET public=excluded.public;
-- Do not change attachments.public here (see header).

CREATE OR REPLACE FUNCTION bf.can_access_storage(bucket text,object_name text,access_mode text)
 RETURNS boolean LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE role_name text:=bf.active_role(); permitted boolean:=false;
BEGIN
 IF role_name IS NULL OR access_mode NOT IN ('read','write') THEN RETURN false; END IF;
 IF access_mode='write' AND role_name NOT IN ('admin','staff') THEN RETURN false; END IF;
 IF bucket='attachments' THEN
  -- Legacy keys did not encode project/record ownership: only admin reads until verified migration.
  IF role_name<>'admin' OR access_mode<>'read' THEN RETURN false; END IF;
  RETURN EXISTS(SELECT 1 FROM bf.documents WHERE file_path=object_name OR right(file_path,length(object_name)+1)='/'||object_name)
   OR EXISTS(SELECT 1 FROM bf.attachments WHERE file_path=object_name OR right(file_path,length(object_name)+1)='/'||object_name)
   OR EXISTS(SELECT 1 FROM bf.galleries WHERE image_path=object_name OR thumbnail_path=object_name
    OR right(image_path,length(object_name)+1)='/'||object_name OR right(thumbnail_path,length(object_name)+1)='/'||object_name)
   OR EXISTS(SELECT 1 FROM bf.system_settings WHERE setting_key='org_seal' AND right(setting_value,length(object_name)+1)='/'||object_name);
 ELSIF bucket='execution-evidence' THEN
  SELECT EXISTS(SELECT 1 FROM bf.documents d JOIN bf.budget_executions e ON e.id=d.execution_id
   WHERE d.bucket_id=bucket AND d.file_path=object_name AND bf.can_read_parent('execution',e.id)
    AND object_name LIKE e.project_id::text||'/'||d.id::text||'/%'
    AND (access_mode='read' OR role_name='admin' OR d.uploaded_by=bf.active_user_id())) INTO permitted;
 ELSIF bucket='project-files' THEN
  SELECT EXISTS(SELECT 1 FROM bf.galleries g WHERE
    ((g.bucket_id=bucket AND g.image_path=object_name) OR (g.thumbnail_bucket_id=bucket AND g.thumbnail_path=object_name))
    AND object_name LIKE g.project_id::text||'/'||g.id::text||'/%' AND bf.can_read_parent('gallery',g.id)
    AND (access_mode='read' OR role_name='admin' OR g.uploaded_by=bf.active_user_id()))
   OR EXISTS(SELECT 1 FROM bf.attachments a WHERE a.bucket_id=bucket AND a.file_path=object_name
    AND bf.attachment_parent_access(to_jsonb(a)) AND object_name LIKE '%/'||a.id::text||'/%'
    AND (access_mode='read' OR role_name='admin' OR a.uploaded_by=bf.active_user_id())
    AND (
      EXISTS(SELECT 1 FROM bf.boards b WHERE b.id=a.board_id AND object_name LIKE b.project_id::text||'/'||a.id::text||'/%')
      OR EXISTS(SELECT 1 FROM bf.galleries g WHERE g.id=a.gallery_id AND object_name LIKE g.project_id::text||'/'||a.id::text||'/%')
      OR EXISTS(SELECT 1 FROM bf.budget_executions e WHERE e.id=a.execution_id AND object_name LIKE e.project_id::text||'/'||a.id::text||'/%')
    )) INTO permitted;
 ELSIF bucket='organization-private' THEN
  SELECT role_name IN ('admin','staff') AND (access_mode='read' OR role_name='admin') AND EXISTS(
   SELECT 1 FROM bf.system_settings s WHERE s.setting_key='org_seal'
    AND s.setting_value='storage://organization-private/'||object_name
    AND object_name LIKE 'organization/'||s.id::text||'/%') INTO permitted;
 ELSIF bucket='newsletter-assets' THEN
  SELECT EXISTS(SELECT 1 FROM bf.public_assets p WHERE p.file_path=object_name
   AND object_name LIKE p.project_id::text||'/'||p.source_gallery_id::text||'/%'
   AND (role_name='admin' OR bf.can_read_parent('gallery',p.source_gallery_id))
   AND (access_mode='read' OR (role_name='admin' AND p.approved_by=bf.active_user_id() AND EXISTS(
    SELECT 1 FROM bf.galleries g WHERE g.id=p.source_gallery_id AND g.project_id=p.project_id
     AND g.is_public IS TRUE AND g.category<>'영수증' AND g.execution_id IS NULL)))) INTO permitted;
 END IF;
 RETURN COALESCE(permitted,false);
END $$;
REVOKE ALL ON FUNCTION bf.can_access_storage(text,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bf.can_access_storage(text,text,text) TO anon,authenticated;

-- Other apps' storage policies are never altered. RESTRICTIVE guards AND-combine with every
-- permissive policy (including other apps' attachments policies), so managed buckets follow only
-- bf.can_access_storage. Guards are per command so the read-only month-folder exception never
-- reaches UPDATE/DELETE. Buckets outside the managed list are unaffected.
DROP POLICY IF EXISTS bf_storage_guard ON storage.objects;
DROP POLICY IF EXISTS bf_storage_guard_select ON storage.objects;
CREATE POLICY bf_storage_guard_select ON storage.objects AS RESTRICTIVE FOR SELECT TO PUBLIC
 USING(bucket_id NOT IN ('attachments','execution-evidence','project-files','organization-private','newsletter-assets')
  OR (bucket_id='attachments' AND name ~ '^[0-9]{4}-(0[1-9]|1[0-2])/[^/]+$')
  OR bf.can_access_storage(bucket_id,name,'read'));
DROP POLICY IF EXISTS bf_storage_guard_insert ON storage.objects;
CREATE POLICY bf_storage_guard_insert ON storage.objects AS RESTRICTIVE FOR INSERT TO PUBLIC
 WITH CHECK(bucket_id NOT IN ('attachments','execution-evidence','project-files','organization-private','newsletter-assets')
  OR bf.can_access_storage(bucket_id,name,'write'));
DROP POLICY IF EXISTS bf_storage_guard_update ON storage.objects;
CREATE POLICY bf_storage_guard_update ON storage.objects AS RESTRICTIVE FOR UPDATE TO PUBLIC
 USING(bucket_id NOT IN ('attachments','execution-evidence','project-files','organization-private','newsletter-assets')
  OR bf.can_access_storage(bucket_id,name,'write'))
 WITH CHECK(bucket_id NOT IN ('attachments','execution-evidence','project-files','organization-private','newsletter-assets')
  OR bf.can_access_storage(bucket_id,name,'write'));
DROP POLICY IF EXISTS bf_storage_guard_delete ON storage.objects;
CREATE POLICY bf_storage_guard_delete ON storage.objects AS RESTRICTIVE FOR DELETE TO PUBLIC
 USING(bucket_id NOT IN ('attachments','execution-evidence','project-files','organization-private','newsletter-assets')
  OR bf.can_access_storage(bucket_id,name,'write'));
DROP POLICY IF EXISTS bf_storage_read ON storage.objects;
CREATE POLICY bf_storage_read ON storage.objects FOR SELECT TO authenticated USING(bf.can_access_storage(bucket_id,name,'read'));
DROP POLICY IF EXISTS bf_storage_insert ON storage.objects;
CREATE POLICY bf_storage_insert ON storage.objects FOR INSERT TO authenticated WITH CHECK(bf.can_access_storage(bucket_id,name,'write'));
DROP POLICY IF EXISTS bf_storage_update ON storage.objects;
CREATE POLICY bf_storage_update ON storage.objects FOR UPDATE TO authenticated USING(bf.can_access_storage(bucket_id,name,'write')) WITH CHECK(bf.can_access_storage(bucket_id,name,'write'));
DROP POLICY IF EXISTS bf_storage_delete ON storage.objects;
CREATE POLICY bf_storage_delete ON storage.objects FOR DELETE TO authenticated USING(bf.can_access_storage(bucket_id,name,'write'));
COMMIT;
