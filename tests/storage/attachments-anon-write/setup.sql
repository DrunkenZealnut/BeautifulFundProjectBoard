-- Minimal stand-in for the shared Supabase project's storage RLS (policies copied from production on 2026-12-09).
-- Only what 202612090001_attachments_block_anon_write.sql touches; not a full Supabase schema.
CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN BYPASSRLS;
CREATE SCHEMA auth; CREATE SCHEMA storage;
CREATE FUNCTION auth.role() RETURNS text LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('request.jwt.claim.role', true),'') $$;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT null::uuid $$;
CREATE FUNCTION storage.foldername(name text) RETURNS text[] LANGUAGE sql IMMUTABLE AS $$ SELECT (string_to_array(name,'/'))[1:array_length(string_to_array(name,'/'),1)-1] $$;
CREATE TABLE storage.objects(id serial primary key, bucket_id text, name text);
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
GRANT USAGE ON SCHEMA storage, auth TO anon, authenticated, service_role;
GRANT ALL ON storage.objects TO anon, authenticated, service_role; GRANT ALL ON SEQUENCE storage.objects_id_seq TO anon, authenticated, service_role;
-- prod policies on attachments (2026-12-09)
CREATE POLICY "Allow delete from attachments" ON storage.objects FOR DELETE TO public USING (bucket_id = 'attachments');
CREATE POLICY "Allow upload to attachments" ON storage.objects FOR INSERT TO public WITH CHECK (bucket_id = 'attachments');
CREATE POLICY "Public read access for attachments" ON storage.objects FOR SELECT TO public USING (bucket_id = 'attachments');
CREATE POLICY "attachments public read" ON storage.objects FOR SELECT USING (bucket_id = 'attachments');
CREATE POLICY "attachments auth insert" ON storage.objects FOR INSERT WITH CHECK (bucket_id = 'attachments' AND auth.role() = 'authenticated');
CREATE POLICY "attachments auth update" ON storage.objects FOR UPDATE USING (bucket_id = 'attachments' AND auth.role() = 'authenticated');
CREATE POLICY "attachments auth delete" ON storage.objects FOR DELETE USING (bucket_id = 'attachments' AND auth.role() = 'authenticated');
-- unrelated public write policy (must not trip the leftover check)
CREATE POLICY "own upload write" ON storage.objects FOR INSERT WITH CHECK (bucket_id = 'uploads' AND (storage.foldername(name))[1] = auth.uid()::text);
INSERT INTO storage.objects(bucket_id,name) VALUES ('attachments','execution/x/1_a.pdf'),('attachments','2026-09/b.pdf'),('attachments','gallery/y/2_c.jpg');
