BEGIN;
SELECT plan(23);
SELECT is((SELECT public FROM storage.buckets WHERE id='attachments'),true,'Shared legacy bucket keeps its public flag for the other app''s old links');
SELECT is((SELECT qual FROM pg_policies WHERE schemaname='storage' AND tablename='objects' AND policyname='other_app_attachments_delete'),
 '((bucket_id = ''attachments''::text) AND (auth.role() = ''authenticated''::text))','Other app storage policy definition is not altered');
SELECT is((SELECT public FROM storage.buckets WHERE id='execution-evidence'),false,'Evidence bucket is private');
INSERT INTO auth.users(id) SELECT ('90000000-0000-0000-0000-'||lpad(i::text,12,'0'))::uuid FROM generate_series(1,4)i ON CONFLICT DO NOTHING;
UPDATE bf.users SET auth_user_id=('90000000-0000-0000-0000-'||right(id::text,12))::uuid;
INSERT INTO bf.project_members SELECT '20000000-0000-0000-0000-000000000001',id FROM bf.users WHERE role<>'admin';
UPDATE bf.documents SET bucket_id='execution-evidence',file_path='20000000-0000-0000-0000-000000000001/40000000-0000-0000-0000-000000000001/test.txt',uploaded_by='10000000-0000-0000-0000-000000000002';
INSERT INTO storage.objects(bucket_id,name) VALUES ('execution-evidence','20000000-0000-0000-0000-000000000001/40000000-0000-0000-0000-000000000001/test.txt');
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='execution-evidence'),1,'Assigned staff can download registered evidence');
SELECT throws_ok($$INSERT INTO storage.objects(bucket_id,name) VALUES('execution-evidence','20000000-0000-0000-0000-000000000002/40000000-0000-0000-0000-000000000001/arbitrary.txt')$$,'42501',NULL,'Foreign project and unregistered path denied');
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000003","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='execution-evidence'),0,'Viewer cannot download raw evidence');
RESET ROLE;
UPDATE bf.users SET is_active=false WHERE role='staff';
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='execution-evidence'),0,'Inactive staff token cannot download evidence');
RESET ROLE;
SET LOCAL ROLE anon;
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='execution-evidence'),0,'Anonymous cannot read private storage');
RESET ROLE;
SET LOCAL ROLE authenticated;
SELECT throws_ok($$INSERT INTO storage.objects(bucket_id,name) VALUES('newsletter-assets','unapproved.txt')$$,'42501',NULL,'No unapproved public asset upload');
RESET ROLE;
INSERT INTO storage.buckets(id,name,public) VALUES('other-app','other-app',false);
INSERT INTO storage.objects(bucket_id,name) VALUES('other-app','existing-rule.txt');
CREATE POLICY unrelated_future_public_read ON storage.objects FOR SELECT TO anon USING(true);
SET LOCAL ROLE anon;
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='execution-evidence'),0,'Broad unrelated policy cannot reopen managed evidence');
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='other-app'),1,'Unrelated bucket retains its read rule');
RESET ROLE;
INSERT INTO storage.objects(bucket_id,name) VALUES ('attachments','2026-08/other-app-notice.pdf'),
 ('attachments','2026-08/nested/other.pdf'),('attachments','gallery/virtual-bfpb.png');
INSERT INTO bf.galleries(id,title,category,image_path,uploaded_by,project_id)
 VALUES('60000000-0000-0000-0000-000000000009','legacy photo','현장사진','https://example.test/storage/v1/object/public/attachments/gallery/virtual-bfpb.png',
  '10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001');
SET LOCAL ROLE anon;
SELECT is((SELECT array_agg(name ORDER BY name) FROM storage.objects WHERE bucket_id='attachments'),ARRAY['2026-08/other-app-notice.pdf'],
 'Anonymous reads only the other app''s top-level month-folder originals in attachments');
SELECT throws_ok($$INSERT INTO storage.objects(bucket_id,name) VALUES('attachments','2026-09/new.pdf')$$,'42501',NULL,'Anonymous cannot add to a month folder');
RESET ROLE;
-- The Storage API sets this before deleting; RLS still decides which rows a caller may remove.
SELECT set_config('storage.allow_delete_query','true',true);
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='attachments' AND name='gallery/virtual-bfpb.png'),0,'Staff cannot read registered legacy BFPB keys');
DELETE FROM storage.objects WHERE bucket_id='attachments' AND name='2026-08/other-app-notice.pdf';
UPDATE storage.objects SET name='2026-08/replaced.pdf' WHERE bucket_id='attachments' AND name='2026-08/other-app-notice.pdf';
SELECT throws_ok($$INSERT INTO storage.objects(bucket_id,name) VALUES('attachments','2026-08/other-app-notice.pdf')
 ON CONFLICT(bucket_id,name) DO UPDATE SET owner_id='x'$$,'42501',NULL,'Signed-in users cannot upsert over a month-folder original');
SELECT lives_ok($$INSERT INTO storage.objects(bucket_id,name) VALUES('other-app-files','2026-10/new.pdf')$$,'Unmanaged bucket keeps its own write rule');
SELECT throws_ok($$INSERT INTO storage.objects(bucket_id,name) VALUES('attachments','2026-09/new.pdf')$$,'42501',NULL,'Signed-in users cannot add to attachments');
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000003","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='attachments' AND name='gallery/virtual-bfpb.png'),0,'Viewer cannot read registered legacy BFPB keys');
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='attachments' AND name='gallery/virtual-bfpb.png'),1,'Admin reads registered legacy BFPB keys');
UPDATE storage.objects SET name='gallery/renamed.png' WHERE bucket_id='attachments';
DELETE FROM storage.objects WHERE bucket_id='attachments';
RESET ROLE;
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='attachments' AND name LIKE '2026-08/%'),2,'Even with the other app''s delete policy, signed-in users and admin cannot delete month-folder originals');
SELECT is((SELECT count(*)::integer FROM storage.objects WHERE bucket_id='attachments' AND name='gallery/virtual-bfpb.png'),1,'Admin cannot delete legacy keys through RLS');
SELECT is((SELECT array_agg(name ORDER BY name) FROM storage.objects WHERE bucket_id='attachments'),
 ARRAY['2026-08/nested/other.pdf','2026-08/other-app-notice.pdf','gallery/virtual-bfpb.png'],'No one renames attachments objects through RLS');
INSERT INTO bf.galleries(id,title,category,image_path,uploaded_by,project_id,is_public)
 VALUES('60000000-0000-0000-0000-000000000001','virtual receipt','영수증','placeholder','10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001',true);
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000001","role":"authenticated"}',true);
SELECT throws_ok($$INSERT INTO bf.public_assets(source_gallery_id,project_id,file_path,sha256,approved_by) VALUES('60000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001/60000000-0000-0000-0000-000000000001/receipt.png',repeat('a',64),'10000000-0000-0000-0000-000000000001')$$,'42501',NULL,'Even admin cannot approve a receipt as a public asset');
RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
