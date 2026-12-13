-- Apply only with the new Auth frontend/API ready and an authenticated administrator verified.
-- Explicitly approve any legacy public app tables with SET bf.security_legacy_tables='["public.users",...]'.
BEGIN;
CREATE OR REPLACE FUNCTION bf.active_user_id() RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT id FROM bf.users WHERE auth_user_id=auth.uid() AND is_active IS TRUE
$$;
CREATE OR REPLACE FUNCTION bf.active_role() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT role FROM bf.users WHERE id=bf.active_user_id()
$$;
CREATE OR REPLACE FUNCTION bf.has_project_access(project_uuid uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT COALESCE(bf.active_role()='admin' OR (project_uuid IS NOT NULL AND EXISTS(
  SELECT 1 FROM bf.project_members WHERE project_id=project_uuid AND user_id=bf.active_user_id())),false)
$$;
CREATE OR REPLACE FUNCTION bf.can_edit_project(project_uuid uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT COALESCE(bf.active_role() IN ('admin','staff') AND bf.has_project_access(project_uuid),false)
$$;
CREATE OR REPLACE FUNCTION bf.can_read_parent(parent_type text,parent_uuid uuid) RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE allowed boolean:=false;
BEGIN
 IF bf.active_user_id() IS NULL THEN RETURN false; END IF;
 IF parent_type='board' THEN
  SELECT bf.has_project_access(project_id) AND (bf.active_role() IN ('admin','staff') OR (is_public AND status='published'))
   INTO allowed FROM bf.boards WHERE id=parent_uuid;
 ELSIF parent_type='gallery' THEN
  SELECT bf.has_project_access(project_id)
   AND (bf.active_role() IN ('admin','staff') OR (is_public AND category<>'영수증' AND execution_id IS NULL))
   AND (execution_id IS NULL OR bf.can_read_parent('execution',execution_id))
   INTO allowed FROM bf.galleries WHERE id=parent_uuid;
 ELSIF parent_type='execution' THEN
  SELECT bf.active_role() IN ('admin','staff') AND bf.has_project_access(project_id)
   INTO allowed FROM bf.budget_executions WHERE id=parent_uuid;
 ELSIF parent_type='schedule' THEN
  SELECT bf.has_project_access(project_id) AND (bf.active_role() IN ('admin','staff') OR is_public)
   INTO allowed FROM bf.schedules WHERE id=parent_uuid;
 ELSIF parent_type='school' THEN
  SELECT bf.active_role() IN ('admin','staff','viewer') AND bf.has_project_access(project_id)
   INTO allowed FROM bf.schools WHERE id=parent_uuid;
 END IF;
 RETURN COALESCE(allowed,false);
END $$;
CREATE OR REPLACE FUNCTION bf.comment_parent_access(row_data jsonb) RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF row_data ? 'parent_type' THEN
  IF row_data->>'board_id' IS NOT NULL OR row_data->>'gallery_id' IS NOT NULL THEN RETURN false; END IF;
  RETURN bf.can_read_parent(row_data->>'parent_type',(row_data->>'parent_id')::uuid);
 END IF;
 IF num_nonnulls(row_data->>'board_id',row_data->>'gallery_id')<>1 THEN RETURN false; END IF;
 IF row_data->>'board_id' IS NOT NULL THEN RETURN bf.can_read_parent('board',(row_data->>'board_id')::uuid); END IF;
 RETURN bf.can_read_parent('gallery',(row_data->>'gallery_id')::uuid);
END $$;
CREATE OR REPLACE FUNCTION bf.attachment_parent_access(row_data jsonb) RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF num_nonnulls(row_data->>'board_id',row_data->>'gallery_id',row_data->>'execution_id')<>1 THEN RETURN false; END IF;
 IF row_data->>'execution_id' IS NOT NULL THEN RETURN bf.can_read_parent('execution',(row_data->>'execution_id')::uuid); END IF;
 IF row_data->>'board_id' IS NOT NULL THEN RETURN bf.can_read_parent('board',(row_data->>'board_id')::uuid); END IF;
 RETURN bf.can_read_parent('gallery',(row_data->>'gallery_id')::uuid);
END $$;

CREATE OR REPLACE FUNCTION bf.current_profile() RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT jsonb_build_object('id',id,'username',username,'name',name,'email',email,'role',role,
  'phone',phone,'organization',organization,'position',position) FROM bf.users WHERE id=bf.active_user_id()
$$;
CREATE OR REPLACE FUNCTION bf.user_directory(project_uuid uuid) RETURNS TABLE(id uuid,name text)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT u.id,u.name::text FROM bf.users u WHERE bf.has_project_access(project_uuid)
  AND (bf.active_role()='admin' OR u.role='admin' OR EXISTS(
   SELECT 1 FROM bf.project_members m WHERE m.user_id=u.id AND m.project_id=project_uuid))
$$;
CREATE OR REPLACE FUNCTION bf.execution_summaries(project_uuid uuid) RETURNS TABLE(
 id uuid,project_id uuid,execution_date date,category_name text,subcategory_id text,subcategory_name text,
 budget_item_id text,budget_item_name text,type text,amount integer,status text)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT e.id,e.project_id,e.execution_date,e.category_name::text,e.subcategory_id::text,e.subcategory_name::text,
  e.budget_item_id::text,e.budget_item_name::text,e.type::text,e.amount,e.status
 FROM bf.budget_executions e WHERE e.project_id=project_uuid AND project_uuid IS NOT NULL
  AND bf.active_role() IN ('admin','staff','viewer') AND bf.has_project_access(project_uuid)
 ORDER BY e.execution_date,e.id
$$;
CREATE OR REPLACE FUNCTION bf.project_settings(project_uuid uuid) RETURNS jsonb
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT jsonb_build_object('org_name',p.organization,'project_name',p.name)
 FROM bf.projects p WHERE p.id=project_uuid AND bf.has_project_access(project_uuid)
$$;
CREATE OR REPLACE FUNCTION bf.school_directory(project_uuid uuid) RETURNS SETOF jsonb
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT jsonb_build_object('id',id,'name',name,'short_name',short_name,'address',address,'phone',phone,
  'website',website,'education_office',education_office,'neis_code',neis_code,'neis_office_code',neis_office_code,
  'status',status) FROM bf.schools WHERE project_id=project_uuid AND bf.has_project_access(project_uuid)
  AND bf.active_role() IN ('admin','staff','viewer')
$$;
CREATE OR REPLACE FUNCTION bf.app_capabilities() RETURNS jsonb
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT CASE WHEN bf.active_user_id() IS NULL THEN NULL ELSE jsonb_build_object(
  'comment_shape',CASE WHEN EXISTS(SELECT 1 FROM information_schema.columns
    WHERE table_schema='bf' AND table_name='comments' AND column_name='parent_type') THEN 'typed_parent' ELSE 'foreign_keys' END,
  'comment_author_name',EXISTS(SELECT 1 FROM information_schema.columns
    WHERE table_schema='bf' AND table_name='comments' AND column_name='author_name'),
  'execution_tax',EXISTS(SELECT 1 FROM information_schema.columns
    WHERE table_schema='bf' AND table_name='budget_executions' AND column_name='income_type')) END
$$;

CREATE OR REPLACE FUNCTION bf.guard_execution_fields() RETURNS trigger LANGUAGE plpgsql SET search_path='' AS $$
BEGIN
 IF bf.active_role()='staff' THEN
  IF TG_OP='INSERT' THEN
   IF NEW.status<>'pending' OR NEW.created_by IS DISTINCT FROM bf.active_user_id()
    OR NEW.approved_by IS NOT NULL OR NEW.approved_at IS NOT NULL THEN
    RAISE EXCEPTION 'Execution fields forbidden' USING ERRCODE='42501'; END IF;
  ELSE
   IF OLD.status<>'pending' OR OLD.created_by IS DISTINCT FROM bf.active_user_id()
    OR (to_jsonb(NEW)-ARRAY['description','amount','payment_method','execution_date','recipient','notes',
     'subcategory_id','subcategory_name','category_name','budget_item_id','budget_item_name','type','updated_at',
     'income_type','gross_amount','income_tax','local_tax','insurance_employee','work_days'])
     IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['description','amount','payment_method','execution_date','recipient','notes',
     'subcategory_id','subcategory_name','category_name','budget_item_id','budget_item_name','type','updated_at',
     'income_type','gross_amount','income_tax','local_tax','insurance_employee','work_days']) THEN
    RAISE EXCEPTION 'Execution fields forbidden' USING ERRCODE='42501'; END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS execution_fields_guard ON bf.budget_executions;
CREATE TRIGGER execution_fields_guard BEFORE INSERT OR UPDATE ON bf.budget_executions
 FOR EACH ROW EXECUTE FUNCTION bf.guard_execution_fields();

-- Remove all old permissive policies, including names not used by the new application.
DO $$ DECLARE t text; p record; cols text; BEGIN
FOREACH t IN ARRAY ARRAY['users','projects','budget_executions','documents','schedules','participants','galleries',
 'boards','attachments','comments','activity_logs','system_settings','recipients','schools','school_textbooks',
 'newsletters','payee_budget_rules','project_members'] LOOP
 IF to_regclass('bf.'||t) IS NULL THEN RAISE EXCEPTION 'Missing expected bf table: %',t; END IF;
 EXECUTE format('ALTER TABLE bf.%I ENABLE ROW LEVEL SECURITY',t);
 FOR p IN SELECT policyname FROM pg_policies WHERE schemaname='bf' AND tablename=t LOOP
  EXECUTE format('DROP POLICY %I ON bf.%I',p.policyname,t);
 END LOOP;
 EXECUTE format('REVOKE ALL ON bf.%I FROM PUBLIC,anon,authenticated',t);
 SELECT string_agg(quote_ident(attname),',') INTO cols FROM pg_attribute
  WHERE attrelid=to_regclass('bf.'||t) AND attnum>0 AND NOT attisdropped;
 EXECUTE format('REVOKE ALL PRIVILEGES (%s) ON TABLE bf.%I FROM PUBLIC,anon,authenticated',cols,t);
 EXECUTE format('GRANT ALL ON bf.%I TO service_role',t);
 IF t<>'users' THEN EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON bf.%I TO authenticated',t); END IF;
END LOOP;
END $$;
GRANT SELECT(id,username,name,email,role,phone,organization,position,is_active,created_at,updated_at) ON bf.users TO authenticated;
CREATE POLICY users_admin_read ON bf.users FOR SELECT TO authenticated USING(bf.active_role()='admin');
CREATE POLICY projects_read ON bf.projects FOR SELECT TO authenticated USING(bf.has_project_access(id));
CREATE POLICY projects_admin_write ON bf.projects FOR ALL TO authenticated USING(bf.active_role()='admin') WITH CHECK(bf.active_role()='admin');
CREATE POLICY members_admin ON bf.project_members FOR ALL TO authenticated USING(bf.active_role()='admin') WITH CHECK(bf.active_role()='admin');
CREATE POLICY members_self_read ON bf.project_members FOR SELECT TO authenticated USING(user_id=bf.active_user_id());
CREATE POLICY executions_read ON bf.budget_executions FOR SELECT TO authenticated USING(bf.can_edit_project(project_id));
CREATE POLICY executions_insert ON bf.budget_executions FOR INSERT TO authenticated WITH CHECK(
 amount>0 AND bf.can_edit_project(project_id) AND (bf.active_role()='admin' OR (created_by=bf.active_user_id() AND status='pending')));
CREATE POLICY executions_update ON bf.budget_executions FOR UPDATE TO authenticated USING(
 bf.can_edit_project(project_id) AND (bf.active_role()='admin' OR (created_by=bf.active_user_id() AND status='pending')))
 WITH CHECK(amount>0 AND bf.can_edit_project(project_id) AND (bf.active_role()='admin' OR (created_by=bf.active_user_id() AND status='pending')));
CREATE POLICY executions_admin_delete ON bf.budget_executions FOR DELETE TO authenticated USING(bf.active_role()='admin');

CREATE POLICY documents_read ON bf.documents FOR SELECT TO authenticated USING(bf.can_read_parent('execution',execution_id));
CREATE POLICY documents_write ON bf.documents FOR ALL TO authenticated USING(bf.can_read_parent('execution',execution_id)
 AND (bf.active_role()='admin' OR uploaded_by=bf.active_user_id())) WITH CHECK(bf.can_read_parent('execution',execution_id)
 AND (bf.active_role()='admin' OR uploaded_by=bf.active_user_id()));
CREATE POLICY schedules_read ON bf.schedules FOR SELECT TO authenticated USING(bf.can_read_parent('schedule',id));
CREATE POLICY schedules_write ON bf.schedules FOR ALL TO authenticated USING(bf.can_edit_project(project_id)) WITH CHECK(bf.can_edit_project(project_id));
CREATE POLICY boards_read ON bf.boards FOR SELECT TO authenticated USING(bf.can_read_parent('board',id));
CREATE POLICY boards_write ON bf.boards FOR ALL TO authenticated USING(bf.can_edit_project(project_id)) WITH CHECK(bf.can_edit_project(project_id));
CREATE POLICY galleries_read ON bf.galleries FOR SELECT TO authenticated USING(bf.can_read_parent('gallery',id));
CREATE POLICY galleries_write ON bf.galleries FOR ALL TO authenticated USING(bf.can_edit_project(project_id)
 AND (execution_id IS NULL OR bf.can_read_parent('execution',execution_id))) WITH CHECK(bf.can_edit_project(project_id)
 AND (execution_id IS NULL OR bf.can_read_parent('execution',execution_id)));
CREATE POLICY participants_read ON bf.participants FOR SELECT TO authenticated USING(bf.active_role() IN ('admin','staff') AND bf.can_read_parent('schedule',schedule_id));
CREATE POLICY participants_write ON bf.participants FOR ALL TO authenticated USING(bf.active_role() IN ('admin','staff') AND bf.can_read_parent('schedule',schedule_id))
 WITH CHECK(bf.active_role() IN ('admin','staff') AND bf.can_read_parent('schedule',schedule_id));
CREATE POLICY attachments_read ON bf.attachments FOR SELECT TO authenticated USING(bf.attachment_parent_access(to_jsonb(attachments)));
CREATE POLICY attachments_write ON bf.attachments FOR ALL TO authenticated USING(bf.active_role() IN ('admin','staff')
 AND bf.attachment_parent_access(to_jsonb(attachments)) AND (bf.active_role()='admin' OR uploaded_by=bf.active_user_id()))
 WITH CHECK(bf.active_role() IN ('admin','staff') AND bf.attachment_parent_access(to_jsonb(attachments))
 AND (bf.active_role()='admin' OR uploaded_by=bf.active_user_id()));
CREATE POLICY comments_read ON bf.comments FOR SELECT TO authenticated USING(bf.comment_parent_access(to_jsonb(comments)));
CREATE POLICY comments_write ON bf.comments FOR ALL TO authenticated USING(bf.comment_parent_access(to_jsonb(comments))
 AND (bf.active_role()='admin' OR (bf.active_role() IN ('staff','participant') AND author_id=bf.active_user_id())))
 WITH CHECK(bf.comment_parent_access(to_jsonb(comments)) AND (bf.active_role()='admin'
 OR (bf.active_role() IN ('staff','participant') AND author_id=bf.active_user_id())));
CREATE POLICY settings_read ON bf.system_settings FOR SELECT TO authenticated USING(bf.active_role() IN ('admin','staff'));
CREATE POLICY settings_admin_write ON bf.system_settings FOR ALL TO authenticated USING(bf.active_role()='admin') WITH CHECK(bf.active_role()='admin');
CREATE POLICY recipients_read ON bf.recipients FOR SELECT TO authenticated USING(bf.active_role() IN ('admin','staff'));
CREATE POLICY recipients_admin_write ON bf.recipients FOR ALL TO authenticated USING(bf.active_role()='admin') WITH CHECK(bf.active_role()='admin');
CREATE POLICY logs_read ON bf.activity_logs FOR SELECT TO authenticated USING(bf.active_role()='admin');
CREATE POLICY logs_insert ON bf.activity_logs FOR INSERT TO authenticated WITH CHECK(bf.active_role() IN ('admin','staff') AND user_id=bf.active_user_id());
CREATE POLICY schools_read ON bf.schools FOR SELECT TO authenticated USING(bf.can_edit_project(project_id));
CREATE POLICY schools_write ON bf.schools FOR ALL TO authenticated USING(bf.can_edit_project(project_id)) WITH CHECK(bf.can_edit_project(project_id));
CREATE POLICY textbooks_read ON bf.school_textbooks FOR SELECT TO authenticated USING(bf.can_read_parent('school',school_id));
CREATE POLICY textbooks_write ON bf.school_textbooks FOR ALL TO authenticated USING(EXISTS(
 SELECT 1 FROM bf.schools s WHERE s.id=school_id AND bf.can_edit_project(s.project_id))) WITH CHECK(EXISTS(
 SELECT 1 FROM bf.schools s WHERE s.id=school_id AND bf.can_edit_project(s.project_id)));
CREATE POLICY newsletters_read ON bf.newsletters FOR SELECT TO authenticated USING(bf.can_edit_project(project_id));
CREATE POLICY newsletters_write ON bf.newsletters FOR ALL TO authenticated USING(bf.can_edit_project(project_id)) WITH CHECK(bf.can_edit_project(project_id));
CREATE POLICY payee_rules_read ON bf.payee_budget_rules FOR SELECT TO authenticated USING(bf.can_edit_project(project_id));
CREATE POLICY payee_rules_write ON bf.payee_budget_rules FOR ALL TO authenticated USING(bf.can_edit_project(project_id)) WITH CHECK(bf.can_edit_project(project_id));

-- Public-schema legacy protection is opt-in to a reviewed list; never guess another app's ownership.
DO $$ DECLARE item text; schema_name text; table_name text; p record; approved jsonb; cols text;
BEGIN
 approved:=COALESCE(NULLIF(current_setting('bf.security_legacy_tables',true),''),'[]')::jsonb;
 FOR item IN SELECT jsonb_array_elements_text(approved) LOOP
  schema_name:=split_part(item,'.',1); table_name:=split_part(item,'.',2);
  IF schema_name<>'public' OR table_name<>ALL(ARRAY['users','projects','budget_executions','documents','schedules',
   'participants','galleries','boards','attachments','comments','activity_logs','system_settings','recipients',
   'schools','school_textbooks','newsletters','payee_budget_rules']) OR item<>schema_name||'.'||table_name THEN
   RAISE EXCEPTION 'Invalid legacy scope'; END IF;
  IF to_regclass(item) IS NULL THEN RAISE EXCEPTION 'Missing approved legacy table'; END IF;
  FOR p IN SELECT policyname FROM pg_policies WHERE schemaname=schema_name AND tablename=table_name LOOP
   EXECUTE format('DROP POLICY %I ON %I.%I',p.policyname,schema_name,table_name);
  END LOOP;
  EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY',schema_name,table_name);
  EXECUTE format('REVOKE ALL ON %I.%I FROM PUBLIC,anon,authenticated',schema_name,table_name);
  SELECT string_agg(quote_ident(attname),',') INTO cols FROM pg_attribute
   WHERE attrelid=to_regclass(item) AND attnum>0 AND NOT attisdropped;
  EXECUTE format('REVOKE ALL PRIVILEGES (%s) ON TABLE %I.%I FROM PUBLIC,anon,authenticated',cols,schema_name,table_name);
 END LOOP;
END $$;
DO $$ DECLARE f record; BEGIN
 FOR f IN SELECT n.nspname,p.proname,pg_get_function_identity_arguments(p.oid) args FROM pg_proc p
 JOIN pg_namespace n ON n.oid=p.pronamespace WHERE (n.nspname='bf') OR (n.nspname='public' AND p.proname='exec_sql') LOOP
  EXECUTE format('REVOKE ALL ON FUNCTION %I.%I(%s) FROM PUBLIC,anon,authenticated',f.nspname,f.proname,f.args);
 END LOOP;
END $$;
GRANT EXECUTE ON FUNCTION bf.active_user_id(),bf.active_role(),bf.has_project_access(uuid),bf.can_edit_project(uuid),
 bf.can_read_parent(text,uuid),bf.comment_parent_access(jsonb),bf.attachment_parent_access(jsonb),bf.current_profile(),
 bf.user_directory(uuid),bf.execution_summaries(uuid),bf.project_settings(uuid),bf.school_directory(uuid),bf.app_capabilities() TO authenticated;
COMMIT;
