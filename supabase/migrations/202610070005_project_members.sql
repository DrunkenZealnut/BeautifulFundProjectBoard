-- Only the verified administrator API calls this atomic replacement operation.
CREATE OR REPLACE FUNCTION bf.set_project_members(user_uuid uuid,project_uuids uuid[])
RETURNS uuid[] LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE approved uuid[];
BEGIN
 IF project_uuids IS NULL OR cardinality(project_uuids)>1000 OR array_position(project_uuids,NULL) IS NOT NULL THEN
  RAISE EXCEPTION 'Invalid project selection' USING ERRCODE='22023';
 END IF;
 PERFORM 1 FROM bf.users WHERE id=user_uuid FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Unknown user' USING ERRCODE='22023'; END IF;
 SELECT COALESCE(array_agg(DISTINCT p ORDER BY p),ARRAY[]::uuid[]) INTO approved FROM unnest(project_uuids) p;
 IF EXISTS(SELECT 1 FROM unnest(approved) p WHERE NOT EXISTS(SELECT 1 FROM bf.projects WHERE id=p)) THEN
  RAISE EXCEPTION 'Unknown project' USING ERRCODE='22023';
 END IF;
 DELETE FROM bf.project_members WHERE user_id=user_uuid;
 INSERT INTO bf.project_members(user_id,project_id) SELECT user_uuid,p FROM unnest(approved) p;
 RETURN approved;
END $$;
REVOKE ALL ON FUNCTION bf.set_project_members(uuid,uuid[]) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION bf.set_project_members(uuid,uuid[]) TO service_role;
