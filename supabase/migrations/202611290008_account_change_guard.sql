-- 마지막 관리자 보호를 저장할 값으로 검사한다(0001 함수 교체, 같은 서명).
-- {"is_active":null}·{"is_active":"off"}처럼 검사와 저장 결과가 다른 값은 거부하고,
-- 대상 관리자가 Auth에 연결돼 있으면 Auth에 연결된 다른 활성 관리자만 대체 관리자로 센다.
BEGIN;
CREATE OR REPLACE FUNCTION bf.apply_account_change(user_uuid uuid,fields jsonb)
 RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE row_before bf.users; row_after bf.users; key text; next_role text; next_active boolean;
BEGIN
 IF jsonb_typeof(fields)<>'object' THEN RAISE EXCEPTION 'Invalid fields' USING ERRCODE='22023'; END IF;
 FOR key IN SELECT jsonb_object_keys(fields) LOOP
  IF key<>ALL(ARRAY['username','email','name','phone','organization','position','role','is_active'])
   OR (key='is_active' AND jsonb_typeof(fields->key)<>'boolean')
   OR (key IN ('username','email','name','role') AND jsonb_typeof(fields->key)<>'string')
   OR (key IN ('phone','organization','position') AND jsonb_typeof(fields->key) NOT IN ('string','null')) THEN
   RAISE EXCEPTION 'Invalid fields' USING ERRCODE='22023'; END IF;
 END LOOP;
 IF fields ? 'role' AND fields->>'role'<>ALL(ARRAY['admin','staff','viewer','participant']) THEN
  RAISE EXCEPTION 'Invalid fields' USING ERRCODE='22023'; END IF;
 LOCK TABLE bf.users IN SHARE ROW EXCLUSIVE MODE;
 SELECT * INTO STRICT row_before FROM bf.users WHERE id=user_uuid FOR UPDATE;
 next_role:=CASE WHEN fields ? 'role' THEN fields->>'role' ELSE row_before.role END;
 next_active:=CASE WHEN fields ? 'is_active' THEN (fields->'is_active')::boolean ELSE row_before.is_active END;
 IF row_before.role='admin' AND row_before.is_active AND NOT (next_role='admin' AND next_active)
  AND NOT EXISTS(SELECT 1 FROM bf.users WHERE role='admin' AND is_active AND id<>user_uuid
   AND (row_before.auth_user_id IS NULL OR auth_user_id IS NOT NULL)) THEN
  RAISE EXCEPTION 'Last active administrator' USING ERRCODE='23514'; END IF;
 UPDATE bf.users SET
  username=CASE WHEN fields ? 'username' THEN fields->>'username' ELSE username END,
  email=CASE WHEN fields ? 'email' THEN fields->>'email' ELSE email END,
  name=CASE WHEN fields ? 'name' THEN fields->>'name' ELSE name END,
  phone=CASE WHEN fields ? 'phone' THEN fields->>'phone' ELSE phone END,
  organization=CASE WHEN fields ? 'organization' THEN fields->>'organization' ELSE organization END,
  position=CASE WHEN fields ? 'position' THEN fields->>'position' ELSE position END,
  role=next_role,is_active=next_active,
  updated_at=now() WHERE id=user_uuid RETURNING * INTO row_after;
 RETURN to_jsonb(row_after)-'password_hash'-'auth_user_id';
END $$;
REVOKE ALL ON FUNCTION bf.apply_account_change(uuid,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION bf.apply_account_change(uuid,jsonb) TO service_role;
COMMIT;
