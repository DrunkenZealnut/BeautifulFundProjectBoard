-- Service-only fixed metadata queries; no SQL string is accepted from HTTP callers.
BEGIN;
CREATE OR REPLACE FUNCTION bf.admin_inspect(operation text,table_name text DEFAULT NULL)
 RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE result jsonb; t text; n bigint;
 app_tables text[]:=ARRAY['users','projects','budget_executions','documents','schedules','participants','galleries',
 'boards','attachments','comments','activity_logs','system_settings','recipients','schools','school_textbooks',
 'newsletters','payee_budget_rules','project_members','account_operations','login_attempt_windows'];
BEGIN
 IF operation<>ALL(ARRAY['list_tables','table_structure','list_rls_policies','table_row_counts','list_indexes','storage_buckets'])
  OR (table_name IS NOT NULL AND (table_name !~ '^[a-z_][a-z0-9_]{0,62}$' OR table_name<>ALL(app_tables))) THEN
  RAISE EXCEPTION 'Unsupported metadata request' USING ERRCODE='22023'; END IF;
 IF operation='list_tables' THEN
  SELECT COALESCE(jsonb_agg(jsonb_build_object('table_name',tablename,'schema','bf') ORDER BY tablename),'[]') INTO result
  FROM pg_tables WHERE schemaname='bf' AND tablename=ANY(app_tables);
 ELSIF operation='table_structure' THEN
  IF table_name IS NULL THEN RAISE EXCEPTION 'Table required' USING ERRCODE='22023'; END IF;
  SELECT COALESCE(jsonb_agg(jsonb_build_object('column_name',c.column_name,'data_type',c.data_type,'is_nullable',c.is_nullable)
   ORDER BY c.ordinal_position),'[]') INTO result FROM information_schema.columns c
   WHERE c.table_schema='bf' AND c.table_name=admin_inspect.table_name;
 ELSIF operation='list_rls_policies' THEN
  SELECT COALESCE(jsonb_agg(jsonb_build_object('table_name',tablename,'policyname',policyname,'cmd',cmd,'roles',roles)),'[]')
   INTO result FROM pg_policies WHERE schemaname='bf' AND tablename=ANY(app_tables);
 ELSIF operation='list_indexes' THEN
  SELECT COALESCE(jsonb_agg(jsonb_build_object('table_name',tablename,'indexname',indexname)),'[]')
   INTO result FROM pg_indexes WHERE schemaname='bf' AND tablename=ANY(app_tables);
 ELSIF operation='storage_buckets' THEN
  SELECT COALESCE(jsonb_agg(jsonb_build_object('id',id,'public',public,'file_size_limit',file_size_limit)),'[]')
   INTO result FROM storage.buckets WHERE id IN ('attachments','execution-evidence','project-files','organization-private','newsletter-assets');
 ELSE
  result:='[]';
  FOREACH t IN ARRAY app_tables LOOP
   IF (table_name IS NULL OR table_name=t) AND to_regclass('bf.'||t) IS NOT NULL THEN
    EXECUTE format('SELECT count(*) FROM bf.%I',t) INTO n;
    result:=result||jsonb_build_array(jsonb_build_object('table_name',t,'row_count',n));
   END IF;
  END LOOP;
 END IF;
 RETURN result;
END $$;
REVOKE ALL ON FUNCTION bf.admin_inspect(text,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION bf.admin_inspect(text,text) TO service_role;
COMMIT;
